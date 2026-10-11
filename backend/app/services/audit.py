"""Audit trail: every document view, field change, decision, rule change and LLM call (metadata only)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.logging_setup import mask_pii
from app.models import AuditEvent


def _mask(value: Any) -> Any:
    if isinstance(value, str):
        return mask_pii(value)
    if isinstance(value, dict):
        return {k: _mask(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask(v) for v in value]
    return value


def audit(
    db: Session,
    principal: Any | None,
    action: str,
    *,
    claim_id: str | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    details: dict[str, Any] | None = None,
    ip: str | None = None,
) -> AuditEvent:
    event = AuditEvent(
        actor_user_id=getattr(principal, "user_id", None),
        actor_username=getattr(principal, "username", None) or ("system" if principal is None else None),
        actor_roles=sorted(str(r) for r in getattr(principal, "roles", []) or []),
        action=action,
        claim_id=claim_id,
        entity_type=entity_type,
        entity_id=entity_id,
        details=_mask(details or {}),
        ip=ip,
    )
    db.add(event)
    return event
