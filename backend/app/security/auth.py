"""Authentication (local JWT or Keycloak OIDC) and role-based access."""
from __future__ import annotations

import hmac
import logging
import threading
from dataclasses import dataclass, field
from datetime import timedelta

import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db, utcnow
from app.enums import STAFF_ROLES, Role
from app.models import User

log = logging.getLogger(__name__)


@dataclass
class Principal:
    user_id: str
    username: str
    full_name: str
    roles: set[str] = field(default_factory=set)
    authority_limit: int | None = None
    party_id: str | None = None
    locale: str = "id"
    auth: str = "local"

    def has(self, *roles: str) -> bool:
        return bool(self.roles & {str(r) for r in roles})

    @property
    def is_staff(self) -> bool:
        return bool(self.roles & {r.value for r in STAFF_ROLES})


def create_access_token(user: User) -> str:
    s = get_settings()
    now = utcnow()
    payload = {
        "sub": user.id,
        "preferred_username": user.username,
        "name": user.full_name,
        "roles": list(user.roles or []),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=s.jwt_ttl_minutes)).timestamp()),
        "iss": "claims-local",
        "typ": "access",
    }
    return jwt.encode(payload, s.jwt_secret, algorithm="HS256")


class _KeycloakVerifier:
    def __init__(self) -> None:
        s = get_settings()
        self.issuer = f"{s.keycloak_url.rstrip('/')}/realms/{s.keycloak_realm}"
        self.jwks = jwt.PyJWKClient(f"{self.issuer}/protocol/openid-connect/certs", cache_keys=True, lifespan=3600)
        self.audience = s.keycloak_audience

    def decode(self, token: str) -> dict:
        key = self.jwks.get_signing_key_from_jwt(token).key
        options = {"verify_aud": bool(self.audience)}
        return jwt.decode(token, key, algorithms=["RS256", "ES256"], issuer=self.issuer, audience=self.audience, options=options)


_kc: _KeycloakVerifier | None = None
_kc_lock = threading.Lock()


def _keycloak() -> _KeycloakVerifier:
    global _kc
    with _kc_lock:
        if _kc is None:
            _kc = _KeycloakVerifier()
    return _kc


def _roles_from_keycloak(claims: dict) -> list[str]:
    s = get_settings()
    roles = set((claims.get("realm_access") or {}).get("roles") or [])
    roles |= set(((claims.get("resource_access") or {}).get(s.keycloak_client_id) or {}).get("roles") or [])
    valid = {r.value for r in Role}
    return sorted(r for r in roles if r in valid)


def principal_for_user(user: User, auth: str = "local") -> Principal:
    return Principal(user_id=user.id, username=user.username, full_name=user.full_name, roles=set(user.roles or []),
                     authority_limit=user.authority_limit, party_id=user.party_id, locale=user.locale or "id", auth=auth)


def authenticate_token(db: Session, token: str) -> Principal:
    s = get_settings()
    try:
        if s.auth_mode == "keycloak":
            claims = _keycloak().decode(token)
        else:
            claims = jwt.decode(token, s.jwt_secret, algorithms=["HS256"], issuer="claims-local")
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "token expired") from exc
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid token") from exc

    if s.auth_mode == "keycloak":
        sub = claims.get("sub")
        user = db.scalar(select(User).where(User.external_subject == sub))
        roles = _roles_from_keycloak(claims)
        if user is None:  # provision on first login; authority limits are managed in the admin screen
            user = User(username=claims.get("preferred_username") or sub, full_name=claims.get("name") or claims.get("preferred_username") or sub,
                        email=claims.get("email"), external_subject=sub, roles=roles)
            db.add(user)
            db.commit()
        elif sorted(user.roles or []) != roles:
            user.roles = roles
            db.commit()
        if not user.active:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "account disabled")
        return principal_for_user(user, "keycloak")

    user = db.get(User, claims.get("sub"))
    if user is None or not user.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "unknown or disabled account")
    return principal_for_user(user, "local")


def get_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    s = get_settings()
    api_key = request.headers.get("x-api-key")
    if api_key:
        if any(hmac.compare_digest(api_key, k) for k in s.integration_api_keys):
            return Principal(user_id="integration", username="integration", full_name="Integration client",
                             roles={Role.INTEGRATION.value}, auth="api_key")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid API key")
    header = request.headers.get("authorization") or ""
    if not header.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token", headers={"WWW-Authenticate": "Bearer"})
    return authenticate_token(db, header.split(" ", 1)[1].strip())


def require(*roles: str):
    allowed = {str(r) for r in roles}

    def dependency(principal: Principal = Depends(get_principal)) -> Principal:
        if not principal.roles & allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "insufficient role")
        return principal

    return dependency


STAFF = tuple(r.value for r in STAFF_ROLES)
DECIDERS = (Role.OFFICER.value, Role.SUPERVISOR.value, Role.COMMITTEE.value)
