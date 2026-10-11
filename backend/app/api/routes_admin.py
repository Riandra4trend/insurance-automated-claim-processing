"""Claims-ops administration, dashboard and system integration endpoints."""
from __future__ import annotations

import csv
import io
import json
import secrets

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import limit_offset, schedule_pipeline
from app.api.schemas import ClaimIn, ConfigDraftIn, LaborRateIn, PolicyPush, PriceItemIn, UserIn, UserPatch, WebhookIn
from app.damage.taxonomy import PARTS
from app.db import get_db, utcnow
from app.enums import ConfigKind, Role
from app.models import (
    AuditEvent,
    Claim,
    FieldCorrection,
    LaborRate,
    PriceListGap,
    PriceListItem,
    User,
    WebhookDelivery,
    WebhookSubscription,
)
from app.rules.jdm import run_tests, validate_jdm
from app.security.auth import STAFF, Principal, require
from app.security.passwords import hash_password
from app.services import claims as claim_svc
from app.services import config_store, dashboard, webhooks
from app.services.audit import audit
from app.services.bulk_import import import_historical
from app.services.checklist import evaluate_checklist
from app.services.errors import Invalid
from app.services.routing import user_authority

router = APIRouter(tags=["admin"])
ADMIN = require(Role.ADMIN)


def _cv(cv) -> dict:
    return {"id": cv.id, "kind": cv.kind, "key": cv.key, "version": cv.version, "status": cv.status, "notes": cv.notes, "content": cv.content,
            "test_report": cv.test_report, "created_at": cv.created_at, "published_at": cv.published_at}


# ------------------------------------------------------------------------------------------------ configs
@router.get("/admin/configs/{kind}")
def list_configs(kind: str, principal: Principal = Depends(require(Role.ADMIN, Role.SUPERVISOR, Role.SIU)), db: Session = Depends(get_db)):
    if kind not in {k.value for k in ConfigKind}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown config kind")
    return {"items": config_store.list_keys(db, kind)}


@router.get("/admin/configs/{kind}/{key}/versions")
def list_versions(kind: str, key: str, principal: Principal = Depends(require(Role.ADMIN, Role.SUPERVISOR, Role.SIU)), db: Session = Depends(get_db)):
    return {"items": [_cv(v) for v in config_store.list_versions(db, kind, key)]}


@router.get("/admin/configs/{kind}/{key}/versions/{version}")
def get_version(kind: str, key: str, version: int, principal: Principal = Depends(require(Role.ADMIN, Role.SUPERVISOR, Role.SIU)), db: Session = Depends(get_db)):
    cv = config_store.get_version(db, kind, key, version)
    if cv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "version not found")
    return _cv(cv)


@router.post("/admin/configs/{kind}/{key}/drafts", status_code=201)
def create_draft(kind: str, key: str, body: ConfigDraftIn, principal: Principal = Depends(require(Role.ADMIN, Role.SIU)), db: Session = Depends(get_db)):
    """Claims ops create a new version; SIU may edit red-flag tables (PRD: rule tables updated by SIU)."""
    if principal.has(Role.SIU) and not principal.has(Role.ADMIN) and not (kind == ConfigKind.RULE and key in ("red_flags", "integrity")):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "SIU may only edit fraud rule tables")
    cv = config_store.create_draft(db, kind, key, body.content, principal.user_id, body.notes)
    audit(db, principal, "CONFIG_DRAFTED", entity_type="config", entity_id=cv.id, details={"kind": kind, "key": key, "version": cv.version})
    db.commit()
    return _cv(cv)


@router.post("/admin/configs/{kind}/{key}/versions/{version}/test")
def test_version(kind: str, key: str, version: int, principal: Principal = Depends(require(Role.ADMIN, Role.SIU)), db: Session = Depends(get_db)):
    cv = config_store.get_version(db, kind, key, version)
    if cv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "version not found")
    errors, report = config_store.validate_content(kind, key, cv.content)
    cv.test_report = {"errors": errors, **report}
    db.commit()
    return cv.test_report


@router.post("/admin/rules/evaluate")
def evaluate_rule(payload: dict, principal: Principal = Depends(require(Role.ADMIN, Role.SIU)), db: Session = Depends(get_db)):
    """Try a JDM table against an input without saving (rule editor playground)."""
    jdm, inp = payload.get("jdm"), payload.get("input") or {}
    errors = validate_jdm(jdm or {})
    if errors:
        return {"errors": errors}
    return {"errors": [], "report": run_tests(jdm, [{"name": "adhoc", "input": inp}])}


@router.post("/admin/configs/{kind}/{key}/versions/{version}/publish")
def publish_version(kind: str, key: str, version: int, principal: Principal = Depends(require(Role.ADMIN, Role.SIU)), db: Session = Depends(get_db)):
    cv = config_store.get_version(db, kind, key, version)
    if cv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "version not found")
    if principal.has(Role.SIU) and not principal.has(Role.ADMIN) and not (kind == ConfigKind.RULE and key in ("red_flags", "integrity")):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "SIU may only publish fraud rule tables")
    try:
        config_store.publish(db, cv, principal.user_id)
    except config_store.ConfigError as exc:
        db.commit()  # keep the test report
        raise Invalid("CONFIG_INVALID", "Validation failed; this version was not published",
                      "Validasi gagal; versi ini tidak dipublikasikan", errors=exc.errors, report=exc.report) from exc
    audit(db, principal, "CONFIG_PUBLISHED", entity_type="config", entity_id=cv.id, details={"kind": kind, "key": key, "version": version})
    db.commit()
    return _cv(cv)


# ------------------------------------------------------------------------------------------------ users / authority
def _user(db: Session, u: User) -> dict:
    return {"id": u.id, "username": u.username, "full_name": u.full_name, "roles": u.roles, "authority_limit": u.authority_limit,
            "effective_authority": user_authority(db, u), "branch": u.branch, "region": u.region, "email": u.email, "active": u.active,
            "max_open_claims": u.max_open_claims, "last_login_at": u.last_login_at}


@router.get("/admin/users")
def list_users(principal: Principal = Depends(require(Role.ADMIN, Role.SUPERVISOR)), db: Session = Depends(get_db), role: str | None = None):
    users = db.scalars(select(User).order_by(User.username)).all()
    if role:
        users = [u for u in users if role in (u.roles or [])]
    return {"items": [_user(db, u) for u in users]}


@router.post("/admin/users", status_code=201)
def create_user(body: UserIn, principal: Principal = Depends(ADMIN), db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.username == body.username.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "username exists")
    u = User(username=body.username.lower(), full_name=body.full_name, roles=list(body.roles), authority_limit=body.authority_limit,
             branch=body.branch, region=body.region, email=body.email, max_open_claims=body.max_open_claims, active=body.active,
             password_hash=hash_password(body.password) if body.password else None)
    db.add(u)
    db.flush()
    audit(db, principal, "USER_CREATED", entity_type="user", entity_id=u.id, details={"username": u.username, "roles": u.roles})
    db.commit()
    return _user(db, u)


@router.patch("/admin/users/{user_id}")
def update_user(user_id: str, body: UserPatch, principal: Principal = Depends(ADMIN), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "user not found")
    changes = body.model_dump(exclude_unset=True)
    if changes.pop("clear_authority_limit", False):
        u.authority_limit = None
    if "password" in changes:
        u.password_hash = hash_password(changes.pop("password"))
    for k, v in changes.items():
        setattr(u, k, list(v) if k == "roles" else v)
    audit(db, principal, "USER_UPDATED", entity_type="user", entity_id=u.id, details={k: v for k, v in changes.items() if k != "password"})
    db.commit()
    return _user(db, u)


# ------------------------------------------------------------------------------------------------ pricing
@router.get("/admin/price-list")
def price_list(principal: Principal = Depends(require(*STAFF)), db: Session = Depends(get_db), make: str | None = None, part: str | None = None,
               limit: int = 200, offset: int = 0):
    limit, offset = limit_offset(limit, offset)
    stmt = select(PriceListItem)
    if make:
        stmt = stmt.where(PriceListItem.make == make.upper())
    if part:
        stmt = stmt.where(PriceListItem.part == part)
    rows = db.scalars(stmt.order_by(PriceListItem.make, PriceListItem.model, PriceListItem.part).limit(limit).offset(offset)).all()
    return {"items": [{"id": r.id, "make": r.make, "model": r.model, "year_from": r.year_from, "year_to": r.year_to, "part": r.part,
                       "price_low": r.price_low, "price_high": r.price_high, "source": r.source, "updated_at": r.updated_at} for r in rows]}


def _validate_price(make: str, part: str, low: int, high: int, y0: int, y1: int) -> None:
    if part not in PARTS:
        raise Invalid("INVALID_PART", f"Unknown part {part}")
    if low > high:
        raise Invalid("INVALID_RANGE", "price_low must be <= price_high")
    if y0 > y1:
        raise Invalid("INVALID_YEARS", "year_from must be <= year_to")


@router.post("/admin/price-list", status_code=201)
def add_price(body: PriceItemIn, principal: Principal = Depends(ADMIN), db: Session = Depends(get_db)):
    _validate_price(body.make, body.part, body.price_low, body.price_high, body.year_from, body.year_to)
    row = PriceListItem(make=body.make.upper(), model=body.model.upper(), year_from=body.year_from, year_to=body.year_to, part=body.part,
                        price_low=body.price_low, price_high=body.price_high, source="INSURER")
    db.add(row)
    for gap in db.scalars(select(PriceListGap).where(PriceListGap.part == body.part, PriceListGap.make == body.make.upper())):
        gap.resolved = True
    audit(db, principal, "PRICE_ADDED", entity_type="price", details=body.model_dump())
    db.commit()
    return {"id": row.id}


@router.delete("/admin/price-list/{item_id}", status_code=204)
def delete_price(item_id: str, principal: Principal = Depends(ADMIN), db: Session = Depends(get_db)):
    row = db.get(PriceListItem, item_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
    db.delete(row)
    audit(db, principal, "PRICE_DELETED", entity_type="price", entity_id=item_id)
    db.commit()
    return Response(status_code=204)


@router.post("/admin/price-list/import")
async def import_prices(file: UploadFile = File(...), principal: Principal = Depends(ADMIN), db: Session = Depends(get_db)):
    """CSV columns: make,model,year_from,year_to,part,price_low,price_high (header required)."""
    text = (await file.read(20 * 1024 * 1024)).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    added, errors = 0, []
    for n, row in enumerate(reader, start=2):
        try:
            low, high = int(row["price_low"]), int(row["price_high"])
            y0, y1 = int(row.get("year_from") or 1990), int(row.get("year_to") or 2100)
            _validate_price(row["make"], row["part"], low, high, y0, y1)
            db.add(PriceListItem(make=row["make"].strip().upper(), model=(row.get("model") or "*").strip().upper(), year_from=y0, year_to=y1,
                                 part=row["part"].strip(), price_low=low, price_high=high, source="CSV"))
            added += 1
        except Exception as exc:  # noqa: BLE001
            errors.append({"line": n, "error": str(exc)[:200]})
    audit(db, principal, "PRICE_IMPORT", details={"added": added, "errors": len(errors)})
    db.commit()
    return {"added": added, "errors": errors[:100]}


@router.get("/admin/labor-rates")
def labor_rates(principal: Principal = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    return {"items": [{"id": r.id, "region": r.region, "rate_per_hour": r.rate_per_hour, "paint_per_panel": r.paint_per_panel}
                      for r in db.scalars(select(LaborRate).order_by(LaborRate.region))]}


@router.put("/admin/labor-rates")
def upsert_labor_rate(body: LaborRateIn, principal: Principal = Depends(ADMIN), db: Session = Depends(get_db)):
    row = db.scalar(select(LaborRate).where(LaborRate.region == body.region.upper())) or LaborRate(region=body.region.upper())
    row.rate_per_hour, row.paint_per_panel = body.rate_per_hour, body.paint_per_panel
    db.add(row)
    audit(db, principal, "LABOR_RATE_SET", details=body.model_dump())
    db.commit()
    return {"id": row.id}


@router.get("/admin/reports/price-list-gaps")
def price_gaps(principal: Principal = Depends(require(*STAFF)), db: Session = Depends(get_db), include_resolved: bool = False):
    """Weekly price-list gap report (PRD risk mitigation for rare models)."""
    stmt = select(PriceListGap).order_by(PriceListGap.occurrences.desc())
    if not include_resolved:
        stmt = stmt.where(PriceListGap.resolved.is_(False))
    return {"items": [{"id": g.id, "make": g.make, "model": g.model, "year": g.year, "part": g.part, "occurrences": g.occurrences,
                       "first_seen_at": g.first_seen_at, "last_seen_at": g.last_seen_at, "resolved": g.resolved} for g in db.scalars(stmt)]}


# ------------------------------------------------------------------------------------------------ webhooks
@router.get("/admin/webhooks")
def list_webhooks(principal: Principal = Depends(ADMIN), db: Session = Depends(get_db)):
    subs = db.scalars(select(WebhookSubscription)).all()
    return {"events": webhooks.EVENTS, "items": [{"id": s.id, "name": s.name, "url": s.url, "events": s.events, "active": s.active, "created_at": s.created_at} for s in subs]}


@router.post("/admin/webhooks", status_code=201)
def create_webhook(body: WebhookIn, principal: Principal = Depends(ADMIN), db: Session = Depends(get_db)):
    unknown = set(body.events) - set(webhooks.EVENTS) - {"*"}
    if unknown:
        raise Invalid("UNKNOWN_EVENTS", f"Unknown events: {sorted(unknown)}")
    sub = WebhookSubscription(name=body.name, url=body.url, secret=body.secret, events=body.events, active=body.active)
    db.add(sub)
    db.flush()
    audit(db, principal, "WEBHOOK_CREATED", entity_type="webhook", entity_id=sub.id, details={"url": body.url, "events": body.events})
    db.commit()
    return {"id": sub.id}


@router.delete("/admin/webhooks/{sub_id}", status_code=204)
def delete_webhook(sub_id: str, principal: Principal = Depends(ADMIN), db: Session = Depends(get_db)):
    sub = db.get(WebhookSubscription, sub_id)
    if sub is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
    sub.active = False
    audit(db, principal, "WEBHOOK_DISABLED", entity_type="webhook", entity_id=sub.id)
    db.commit()
    return Response(status_code=204)


@router.get("/admin/webhooks/deliveries")
def deliveries(principal: Principal = Depends(ADMIN), db: Session = Depends(get_db), limit: int = 100, offset: int = 0):
    limit, offset = limit_offset(limit, offset)
    rows = db.scalars(select(WebhookDelivery).order_by(WebhookDelivery.created_at.desc()).limit(limit).offset(offset)).all()
    return {"items": [{"id": d.id, "subscription_id": d.subscription_id, "event": d.event, "status": d.status, "attempts": d.attempts,
                       "last_status_code": d.last_status_code, "last_error": d.last_error, "created_at": d.created_at, "delivered_at": d.delivered_at}
                      for d in rows]}


# ------------------------------------------------------------------------------------------------ data
@router.post("/admin/bulk-import")
async def bulk_import(claims_jsonl: UploadFile = File(...), photos_zip: UploadFile | None = File(default=None),
                      principal: Principal = Depends(ADMIN), db: Session = Depends(get_db)):
    data = await claims_jsonl.read(200 * 1024 * 1024)
    photos = await photos_zip.read(1024 * 1024 * 1024) if photos_zip is not None else None
    result = import_historical(db, data, photos, principal)
    db.commit()
    return result


@router.get("/admin/audit")
def audit_log(principal: Principal = Depends(require(Role.ADMIN, Role.SUPERVISOR)), db: Session = Depends(get_db), claim_id: str | None = None,
              action: str | None = None, limit: int = 100, offset: int = 0):
    limit, offset = limit_offset(limit, offset)
    stmt = select(AuditEvent)
    if claim_id:
        stmt = stmt.where(AuditEvent.claim_id == claim_id)
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    rows = db.scalars(stmt.order_by(AuditEvent.at.desc()).limit(limit).offset(offset)).all()
    return {"items": [{"id": e.id, "at": e.at, "actor": e.actor_username, "roles": e.actor_roles, "action": e.action, "claim_id": e.claim_id,
                       "entity_type": e.entity_type, "entity_id": e.entity_id, "details": e.details, "ip": e.ip} for e in rows]}


@router.get("/admin/training/corrections")
def export_corrections(principal: Principal = Depends(ADMIN), db: Session = Depends(get_db), only_new: bool = True):
    """Officer corrections as JSONL training data (CL-FR-23). Contains personal data: admin only, audited."""
    stmt = select(FieldCorrection).order_by(FieldCorrection.created_at)
    if only_new:
        stmt = stmt.where(FieldCorrection.exported_at.is_(None))
    rows = db.scalars(stmt).all()
    now = utcnow()
    lines = []
    for r in rows:
        lines.append(json.dumps({"doc_type": r.doc_type, "field": r.field_name, "old_value": r.old_value, "new_value": r.new_value,
                                 "old_confidence": r.old_confidence, "old_source": r.old_source, "page_id": r.page_id, "bbox": r.bbox,
                                 "claim_id": r.claim_id, "corrected_at": r.created_at.isoformat()}, ensure_ascii=False, default=str))
        r.exported_at = now
    audit(db, principal, "TRAINING_EXPORT", details={"rows": len(rows)})
    db.commit()
    return StreamingResponse(iter([("\n".join(lines) + "\n").encode()]), media_type="application/x-ndjson",
                             headers={"Content-Disposition": "attachment; filename=corrections.jsonl"})


@router.get("/dashboard", tags=["dashboard"])
def get_dashboard(days: int = Query(default=30, ge=1, le=365), principal: Principal = Depends(require(Role.SUPERVISOR, Role.ADMIN, Role.COMMITTEE, Role.SIU)),
                  db: Session = Depends(get_db)):
    return dashboard.metrics(db, days)


# ------------------------------------------------------------------------------------------------ integration (API key)
@router.post("/integration/claims", tags=["integration"], status_code=201)
def integration_create_claim(body: ClaimIn, principal: Principal = Depends(require(Role.INTEGRATION)), db: Session = Depends(get_db)):
    """Partner / WhatsApp intake. Files are then uploaded with POST /claims/{id}/files using the same API key."""
    claim = claim_svc.create_claim(db, principal, body.model_dump(exclude_none=True) | {"claimant": body.claimant.model_dump(exclude_none=True) if body.claimant else None})
    claim.checklist_status = evaluate_checklist(db, claim)
    db.commit()
    return {"id": claim.id, "claim_number": claim.claim_number, "status": claim.status, "checklist": claim.checklist_status}


@router.post("/integration/policies", tags=["integration"])
def integration_policy_push(body: PolicyPush, principal: Principal = Depends(require(Role.INTEGRATION, Role.ADMIN)), db: Session = Depends(get_db)):
    """Core system pushes a new / renewed / endorsed policy (e.g. sum-insured increase -> red-flag rule)."""
    from app.core_system.client import upsert_policy

    policy = upsert_policy(db, body.model_dump(mode="json"), "CORE")
    open_claims = db.scalars(select(Claim).where(Claim.policy_number == policy.policy_number, Claim.status.in_(
        ["TRIAGED", "IN_REVIEW", "AWAITING_DOCUMENTS", "INFO_REQUESTED"]))).all()
    for c in open_claims:
        schedule_pipeline(db, c, "policy_updated")
    audit(db, principal, "POLICY_PUSHED", entity_type="policy", entity_id=policy.id, details={"policy_number": policy.policy_number, "retriaged": len(open_claims)})
    db.commit()
    return {"policy_number": policy.policy_number, "retriaged_claims": len(open_claims)}


@router.post("/admin/integration/api-key", tags=["integration"])
def generate_api_key(principal: Principal = Depends(ADMIN)):
    """Generates a random key to add to INTEGRATION_API_KEYS (keys are configured, never stored in the database)."""
    return {"api_key": secrets.token_urlsafe(32), "note": "Add to INTEGRATION_API_KEYS and restart the API."}

