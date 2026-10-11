"""Authentication, metadata for the UI, health checks."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api.common import client_ip
from app.api.schemas import LoginIn, RegisterIn
from app.config import get_settings
from app.core_system.client import normalize_policy_number
from app.damage.taxonomy import DAMAGE_TYPE_LABELS, PARTS
from app.db import get_db, utcnow
from app.enums import ClaimType, Extension, Peril, Role
from app.i18n import (
    CLAIM_STATUS_LABELS,
    CLAIM_TYPE_LABELS,
    DECISION_REASONS,
    DECISION_TYPE_LABELS,
    DOC_TYPES,
    EXTENSION_LABELS,
    PERIL_LABELS,
    PHOTO_SLOTS,
    RECOMMENDATION_TITLES,
)
from app.models import Policy, User
from app.normalize.nik import clean_nik, parse_nik
from app.rules.defaults import CHECKLIST_DEFAULTS
from app.security.auth import Principal, create_access_token, get_principal, principal_for_user
from app.security.crypto import get_crypto
from app.security.passwords import hash_password, verify_password
from app.services import config_store
from app.services.audit import audit
from app.services.claims import upsert_party
from app.storage import get_store

router = APIRouter()


class LoginThrottle:
    """Sliding-window limit on failed local logins (per IP + username, and per IP). Keycloak has its own
    brute-force protection; this protects AUTH_MODE=local. Single-process memory: put a shared limiter at the
    gateway when running several API replicas with local auth."""

    def __init__(self, per_user: int = 8, per_ip: int = 30, window_seconds: int = 900):
        self.per_user, self.per_ip, self.window = per_user, per_ip, window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        q = self._failures[key]
        while q and now - q[0] > self.window:
            q.popleft()
        return q

    def retry_after(self, ip: str, username: str) -> int:
        now = time.monotonic()
        with self._lock:
            for key, limit in ((f"{ip}|{username}", self.per_user), (f"{ip}|*", self.per_ip)):
                q = self._prune(key, now)
                if len(q) >= limit:
                    return int(self.window - (now - q[0])) + 1
        return 0

    def failed(self, ip: str, username: str) -> None:
        now = time.monotonic()
        with self._lock:
            for key in (f"{ip}|{username}", f"{ip}|*"):
                self._failures[key].append(now)

    def succeeded(self, ip: str, username: str) -> None:
        with self._lock:
            self._failures.pop(f"{ip}|{username}", None)


throttle = LoginThrottle()


def _me(user: User, db: Session | None = None) -> dict:
    out = {"id": user.id, "username": user.username, "full_name": user.full_name, "roles": user.roles, "locale": user.locale,
           "authority_limit": user.authority_limit, "branch": user.branch}
    if db is not None:
        from app.services.routing import role_limits, user_authority

        out["effective_authority"] = user_authority(db, user)  # None = unlimited; 0 = no approval authority
        out["role_limits"] = role_limits(db)
    return out


@router.post("/auth/login", tags=["auth"])
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    if get_settings().auth_mode != "local":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Use the Keycloak login (AUTH_MODE=keycloak)")
    ip, username = client_ip(request) or "?", body.username.lower()
    wait = throttle.retry_after(ip, username)
    if wait:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed attempts; try again later", headers={"Retry-After": str(wait)})
    user = db.scalar(select(User).where(User.username == username))
    if user is None or not user.active or not verify_password(body.password, user.password_hash):
        throttle.failed(ip, username)
        audit(db, None, "LOGIN_FAILED", details={"username": body.username[:60]}, ip=client_ip(request))
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password")
    throttle.succeeded(ip, username)
    user.last_login_at = utcnow()
    audit(db, principal_for_user(user), "LOGIN", ip=client_ip(request))
    db.commit()
    return {"access_token": create_access_token(user), "token_type": "bearer", "user": _me(user, db)}


@router.post("/auth/register", tags=["auth"], status_code=201)
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    """Policyholder self-registration: the NIK must match the insured on the policy (blind-index comparison)."""
    if get_settings().auth_mode != "local":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Registration is handled by Keycloak")
    nik = clean_nik(body.nik)
    if not parse_nik(nik).valid:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid NIK")
    policy = db.scalar(select(Policy).where(Policy.policy_number == normalize_policy_number(body.policy_number)))
    if policy is None or not policy.insured_nik_hash or policy.insured_nik_hash != get_crypto().blind_index(nik, "nik"):
        audit(db, None, "REGISTER_FAILED", details={"policy_number": body.policy_number}, ip=client_ip(request))
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Policy number and NIK do not match our records")
    if db.scalar(select(User).where(User.username == body.username.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Username already taken")
    party = upsert_party(db, {"name": body.full_name.upper(), "nik": nik, "phone": body.phone, "email": body.email})
    user = User(username=body.username.lower(), full_name=body.full_name, roles=[Role.POLICYHOLDER.value], email=body.email,
                password_hash=hash_password(body.password), party_id=party.id)
    db.add(user)
    db.flush()
    audit(db, principal_for_user(user), "REGISTERED", ip=client_ip(request))
    db.commit()
    return {"access_token": create_access_token(user), "token_type": "bearer", "user": _me(user, db)}


@router.get("/auth/me", tags=["auth"])
def me(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    user = db.get(User, principal.user_id)
    if user is None:
        return {"id": principal.user_id, "username": principal.username, "full_name": principal.full_name, "roles": sorted(principal.roles)}
    return _me(user, db)


@router.get("/auth/config", tags=["auth"])
def auth_config():
    s = get_settings()
    return {"mode": s.auth_mode, "keycloak": {"url": s.keycloak_url, "realm": s.keycloak_realm, "client_id": s.keycloak_client_id}
            if s.auth_mode == "keycloak" else None, "environment": s.environment}


@router.get("/meta", tags=["meta"])
def meta(db: Session = Depends(get_db)):
    s = get_settings()
    types = [t.value for t in ClaimType if t != ClaimType.HEALTH or s.health_claims_enabled]
    checklists = {t: config_store.get_content(db, "CHECKLIST", t) if t in CHECKLIST_DEFAULTS else {"items": []} for t in types}
    return {
        "claim_types": types,
        "perils": [p.value for p in Peril],
        "extensions": [e.value for e in Extension],
        "doc_types": DOC_TYPES,
        "photo_slots": {k: {"label": v[0], "hint": v[1]} for k, v in PHOTO_SLOTS.items()},
        "checklists": checklists,
        "claim_statuses": CLAIM_STATUS_LABELS,
        "recommendations": RECOMMENDATION_TITLES,
        "decision_reasons": {k: {"types": v["types"], "label": v["label"]} for k, v in DECISION_REASONS.items()},
        "parts": {k: {"label": {"id": v["label"][0], "en": v["label"][1]}, "group": v["group"], "zone": v["zone"]} for k, v in PARTS.items()},
        "damage_types": {k: {"id": v[0], "en": v[1]} for k, v in DAMAGE_TYPE_LABELS.items()},
        "labels": {"claim_types": CLAIM_TYPE_LABELS, "perils": PERIL_LABELS, "extensions": EXTENSION_LABELS,
                   "decision_types": DECISION_TYPE_LABELS},
        "limits": {"max_files_per_claim": s.max_files_per_claim, "max_file_mb": s.max_file_mb, "max_pdf_pages": s.max_pdf_pages,
                   "accepted": ["application/pdf", "image/jpeg", "image/png", "image/heic"]},
        "features": {"p1": s.p1_features, "health_claims": s.health_claims_enabled, "llm": s.llm_enabled,
                     "hide_recommendation_until_evidence_viewed": s.hide_recommendation_until_evidence_viewed},
    }


@router.get("/health", tags=["health"])
def health():
    return {"status": "ok"}


@router.get("/health/ready", tags=["health"])
def ready(db: Session = Depends(get_db)):
    s = get_settings()
    checks = {}
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["database"] = f"error: {exc.__class__.__name__}"
    checks["storage"] = "ok" if get_store().ping() else "error"
    from app.damage.detector import get_damage_model
    from app.ocr.engines import ocr_versions
    from app.vision.embedding import get_embedder

    ai = {"ocr": ocr_versions(), "embedding": get_embedder().name,
          "damage_model": (lambda m: m.version if m else "none")(get_damage_model("REAL")), "llm_enabled": s.llm_enabled}
    ok = checks["database"] == "ok" and checks["storage"] == "ok"
    if not ok:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, {"checks": checks, "ai": ai})
    return {"status": "ready", "checks": checks, "ai": ai, "environment": s.environment}
