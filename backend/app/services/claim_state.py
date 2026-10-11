"""Single place for claim status changes: timestamps and SLA pause/resume while waiting for the customer."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.db import utcnow
from app.enums import FINAL_CLAIM_STATUSES, SLA_PAUSED_STATUSES, ClaimStatus
from app.models import Claim
from app.services.audit import audit


def set_status(db: Session, claim: Claim, new_status: str, principal=None, reason: str | None = None) -> None:
    old = claim.status
    if old == new_status:
        return
    now = utcnow()
    was_paused, will_pause = old in SLA_PAUSED_STATUSES, new_status in SLA_PAUSED_STATUSES
    if will_pause and not was_paused:
        claim.sla_paused_at = now
    elif was_paused and not will_pause and claim.sla_paused_at is not None:
        if claim.sla_due_at is not None:
            claim.sla_due_at = claim.sla_due_at + (now - claim.sla_paused_at)
        claim.sla_paused_at = None
    claim.status = new_status
    if new_status == ClaimStatus.TRIAGED and claim.triaged_at is None:
        claim.triaged_at = now
    if new_status in (ClaimStatus.APPROVED, ClaimStatus.DECLINED):
        claim.decided_at = now
    if new_status in FINAL_CLAIM_STATUSES and new_status != ClaimStatus.APPROVED:
        claim.closed_at = claim.closed_at or now
    audit(db, principal, "STATUS_CHANGED", claim_id=claim.id, entity_type="claim", entity_id=claim.id,
          details={"from": old, "to": new_status, "reason": reason})
