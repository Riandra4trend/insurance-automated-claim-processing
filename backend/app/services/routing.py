"""Routing by authority limit, risk and workload (CL-FR-72) and queue priority with SLA timers (CL-FR-82)."""
from __future__ import annotations

import math
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import utcnow
from app.enums import ClaimStatus, Role
from app.models import Claim, User
from app.services import config_store

OPEN_REVIEW_STATUSES = [ClaimStatus.TRIAGED, ClaimStatus.IN_REVIEW, ClaimStatus.AWAITING_DOCUMENTS, ClaimStatus.INFO_REQUESTED,
                        ClaimStatus.PENDING_APPROVAL]


def role_limits(db: Session) -> dict[str, int | None]:
    return {k.lower(): v for k, v in (config_store.authority_settings(db).get("limits") or {}).items()}


def user_authority(db: Session, user: Any) -> int | None:
    """Personal limit if set (capped by the role ceiling), else the highest role default. None = unlimited."""
    limits = role_limits(db)
    roles = set(getattr(user, "roles", None) or [])
    if Role.COMMITTEE in roles:
        ceiling = limits.get("committee")
    elif Role.SUPERVISOR in roles:
        ceiling = limits.get("supervisor")
    elif Role.OFFICER in roles:
        ceiling = limits.get("officer")
    else:
        return 0
    personal = getattr(user, "authority_limit", None)
    if personal is None:
        return ceiling
    return personal if ceiling is None else min(personal, ceiling)


def approval_role_for(db: Session, amount: int | None) -> str:
    limits = role_limits(db)
    amount = amount or 0
    officer, supervisor = limits.get("officer"), limits.get("supervisor")
    if officer is None or amount <= officer:
        return Role.OFFICER.value
    if supervisor is None or amount <= supervisor:
        return Role.SUPERVISOR.value
    return Role.COMMITTEE.value


def priority_score(net_high: int | None, fraud: float | None, boost: float) -> float:
    value = min(40.0, 8.0 * math.log2(1 + (net_high or 0) / 5_000_000))
    risk = 0.4 * (fraud or 0)
    return round(value + risk + boost, 2)


def officer_load(db: Session) -> dict[str, int]:
    rows = db.execute(select(Claim.assigned_to_user_id, func.count(Claim.id))
                      .where(Claim.assigned_to_user_id.is_not(None), Claim.status.in_([s.value for s in OPEN_REVIEW_STATUSES]))
                      .group_by(Claim.assigned_to_user_id)).all()
    return {uid: n for uid, n in rows}


def pick_officer(db: Session, amount: int | None, exclude: set[str] | None = None) -> User | None:
    officers = [u for u in db.scalars(select(User).where(User.active.is_(True))) if Role.OFFICER in (u.roles or [])]
    officers = [u for u in officers if u.id not in (exclude or set())]
    if not officers:
        return None
    load = officer_load(db)
    available = [u for u in officers if load.get(u.id, 0) < (u.max_open_claims or 40)] or officers

    def key(u: User):
        auth = user_authority(db, u)
        can_approve = auth is None or (amount or 0) <= auth
        return (not can_approve, load.get(u.id, 0), -(auth or 10**15))

    return sorted(available, key=key)[0]


def apply_routing(db: Session, claim: Claim, routing_rows: list[dict[str, Any]], net_high: int | None, fraud: float | None) -> dict[str, Any]:
    queue = next((r.get("queue") for r in routing_rows if r.get("queue")), "STANDARD")
    sla_hours = next((r.get("sla_hours") for r in routing_rows if r.get("sla_hours")), 24)
    boost = sum(float(r.get("priority_boost") or 0) for r in routing_rows)
    now = utcnow()
    if claim.sla_due_at is None or claim.queue != queue:
        claim.sla_due_at = now + timedelta(hours=float(sla_hours))
        claim.sla_breached = False
    claim.queue = queue
    claim.priority_score = priority_score(net_high, fraud, boost + (30 if claim.sla_breached else 0))
    claim.approval_role_required = approval_role_for(db, net_high)
    assigned = None
    if claim.assigned_to_user_id is None:
        officer = pick_officer(db, net_high)
        if officer is not None:
            claim.assigned_to_user_id = officer.id
            claim.assigned_at = now
            assigned = officer.username
    return {"queue": queue, "sla_hours": sla_hours, "priority_boost": boost, "approval_role": claim.approval_role_required,
            "assigned_to": assigned or (claim.assigned_to.username if claim.assigned_to else None)}
