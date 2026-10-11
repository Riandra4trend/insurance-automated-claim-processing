"""Surveyor assignment when damage confidence is low or value is high (CL-FR-83, P1)."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.damage.taxonomy import PARTS
from app.db import utcnow
from app.enums import DamageSource, Role, SurveyStatus
from app.models import Claim, DamageFinding, SurveyAssignment, User
from app.rules.runtime import get_rules
from app.services.audit import audit
from app.services.errors import Conflict, Forbidden, Invalid, NotFound


def assign_surveyor(db: Session, principal, claim: Claim, surveyor_id: str | None, reason: str, due_hours: int = 48) -> SurveyAssignment:
    if surveyor_id:
        surveyor = db.get(User, surveyor_id)
    else:  # least loaded surveyor
        surveyors = [u for u in db.scalars(select(User).where(User.active.is_(True))) if Role.SURVEYOR in (u.roles or [])]
        if not surveyors:
            raise Invalid("NO_SURVEYOR", "No active surveyor is configured")
        open_counts = {u.id: len(db.scalars(select(SurveyAssignment.id).where(SurveyAssignment.surveyor_user_id == u.id,
                                                                             SurveyAssignment.status == SurveyStatus.ASSIGNED)).all()) for u in surveyors}
        surveyor = min(surveyors, key=lambda u: open_counts[u.id])
    if surveyor is None or Role.SURVEYOR not in (surveyor.roles or []):
        raise Invalid("INVALID_SURVEYOR", "Assignee is not a surveyor")
    if db.scalar(select(SurveyAssignment).where(SurveyAssignment.claim_id == claim.id, SurveyAssignment.status == SurveyStatus.ASSIGNED)):
        raise Conflict("SURVEY_OPEN", "A survey is already assigned for this claim")
    a = SurveyAssignment(claim_id=claim.id, surveyor_user_id=surveyor.id, reason=reason, status=SurveyStatus.ASSIGNED,
                         due_at=utcnow() + timedelta(hours=due_hours), assigned_by_user_id=principal.user_id)
    db.add(a)
    db.flush()
    audit(db, principal, "SURVEYOR_ASSIGNED", claim_id=claim.id, entity_type="survey", entity_id=a.id, details={"surveyor": surveyor.username, "reason": reason})
    return a


def add_finding(db: Session, principal, claim: Claim, data: dict[str, Any], source: str) -> DamageFinding:
    part, dtype = data.get("part"), data.get("damage_type")
    if part not in PARTS:
        raise Invalid("INVALID_PART", f"Unknown part {part}")
    if dtype not in ("DENT", "SCRATCH", "CRACK", "SHATTERED_GLASS", "BROKEN_LAMP", "TEAR"):
        raise Invalid("INVALID_DAMAGE_TYPE", f"Unknown damage type {dtype}")
    severity, action = data.get("severity"), data.get("repair_action")
    if not severity or not action:
        sev, _ = get_rules().first(db, "severity", {"damage_type": dtype, "part_group": PARTS[part]["group"], "area_ratio": data.get("area_ratio") or 0.1})
        severity, action = severity or sev.get("severity"), action or sev.get("action")
    f = DamageFinding(claim_id=claim.id, page_id=data.get("page_id"), part=part, damage_type=dtype, severity=severity, repair_action=action,
                      confidence=0.95, bbox=data.get("bbox"), polygon=data.get("polygon"), area_ratio=data.get("area_ratio"), source=source,
                      note=data.get("note"), created_by_user_id=principal.user_id)
    db.add(f)
    db.flush()
    audit(db, principal, "DAMAGE_FINDING_ADDED", claim_id=claim.id, entity_type="damage", entity_id=f.id, details={"part": part, "type": dtype, "source": source})
    return f


def complete_survey(db: Session, principal, assignment: SurveyAssignment, report: dict[str, Any]) -> SurveyAssignment:
    if assignment.surveyor_user_id != principal.user_id and not principal.has(Role.SUPERVISOR, Role.ADMIN):
        raise Forbidden("NOT_ASSIGNED", "This survey is assigned to another surveyor")
    if assignment.status != SurveyStatus.ASSIGNED:
        raise Conflict("SURVEY_CLOSED", "Survey already completed")
    claim = db.get(Claim, assignment.claim_id)
    if claim is None:
        raise NotFound("CLAIM_NOT_FOUND", "Claim not found")
    for finding in report.get("findings") or []:
        add_finding(db, principal, claim, finding, DamageSource.SURVEYOR)
    assignment.report = {k: v for k, v in report.items() if k != "findings"} | {"findings_added": len(report.get("findings") or [])}
    assignment.status = SurveyStatus.COMPLETED
    assignment.completed_at = utcnow()
    audit(db, principal, "SURVEY_COMPLETED", claim_id=claim.id, entity_type="survey", entity_id=assignment.id)
    return assignment
