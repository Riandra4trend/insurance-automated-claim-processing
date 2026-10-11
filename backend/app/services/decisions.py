"""Officer decisions with reason codes, authority limits and four-eyes sign-off (CL-FR-72/73).

* APPROVE within the decider's authority -> final; above -> PENDING_APPROVAL for supervisor / committee.
* DECLINE always needs sign-off by another supervisor (wrong "not covered" harms customers).
* REQUEST_INFO -> INFO_REQUESTED + customer message draft (reviewed before sending).
* REFER_TO_INVESTIGATION -> REFERRED_TO_SIU + SIU case. A fraud score never declines by itself.
* ESCALATE -> PENDING_APPROVAL for supervisor guidance.
Every decision records whether it agrees with the recommendation (override tracking + calibration).
"""
from __future__ import annotations

import random
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import utcnow
from app.enums import (
    APPROVAL_RANK,
    RECOMMENDATION_IMPLIES,
    ClaimStatus,
    DecisionStatus,
    DecisionType,
    RecommendationStatus,
    Role,
)
from app.i18n import DECISION_REASONS
from app.models import Claim, Decision, Recommendation, SIUCase, User
from app.security.auth import Principal
from app.services import webhooks
from app.services.audit import audit
from app.services.calibration import calibrator
from app.services.claim_state import set_status
from app.services.errors import Conflict, Forbidden, Invalid, NotFound
from app.services.routing import approval_role_for, user_authority

DECIDABLE = {ClaimStatus.TRIAGED, ClaimStatus.IN_REVIEW, ClaimStatus.AWAITING_DOCUMENTS, ClaimStatus.INFO_REQUESTED, ClaimStatus.REFERRED_TO_SIU}


def _role_of(principal: Principal) -> str:
    for role in (Role.COMMITTEE, Role.SUPERVISOR, Role.OFFICER):
        if principal.has(role):
            return role.value
    return ""


def _current_rec(db: Session, claim: Claim) -> Recommendation | None:
    return db.scalar(select(Recommendation).where(Recommendation.claim_id == claim.id, Recommendation.is_current.is_(True)))


def _push_core(db: Session, claim: Claim, decision: Decision) -> None:
    from app.pipeline.jobs import enqueue

    enqueue(db, "CORE_PUSH", claim.id, payload={"decision_id": decision.id}, priority=0, max_attempts=10)


def _finalize(db: Session, claim: Claim, decision: Decision, principal: Principal) -> None:
    if decision.decision_type == DecisionType.APPROVE:
        claim.approved_amount = decision.amount_approved
        set_status(db, claim, ClaimStatus.APPROVED, principal, "decision approved")
    elif decision.decision_type == DecisionType.DECLINE:
        set_status(db, claim, ClaimStatus.DECLINED, principal, "decision declined")
    claim.audit_sample = random.random() < get_settings().audit_sample_rate  # random QA sample against rubber-stamping
    webhooks.emit(db, "claim.decided", claim, {"decision": {"type": decision.decision_type, "reason_code": decision.reason_code,
                                                            "amount": decision.amount_approved}})
    _push_core(db, claim, decision)


def decide(db: Session, principal: Principal, claim: Claim, decision_type: str, reason_code: str, notes: str | None = None,
           amount_approved: int | None = None, requested_items: list[Any] | None = None) -> Decision:
    if not principal.has(Role.OFFICER, Role.SUPERVISOR, Role.COMMITTEE):
        raise Forbidden("NOT_A_DECIDER", "Only claims officers, supervisors or committee members can decide")
    if decision_type not in {d.value for d in DecisionType}:
        raise Invalid("INVALID_DECISION", f"Unknown decision {decision_type}")
    reason = DECISION_REASONS.get(reason_code)
    if reason is None or decision_type not in reason["types"]:
        raise Invalid("INVALID_REASON_CODE", f"Reason code {reason_code} is not valid for {decision_type}", f"Kode alasan {reason_code} tidak valid untuk {decision_type}")
    if reason_code == "OTHER" and not (notes or "").strip():
        raise Invalid("NOTE_REQUIRED", "A note is required with reason OTHER", "Catatan wajib diisi untuk alasan Lainnya")
    if claim.status not in DECIDABLE:
        raise Conflict("NOT_DECIDABLE", f"Claim in status {claim.status} cannot be decided", f"Klaim berstatus {claim.status} tidak dapat diputuskan")
    if claim.status == ClaimStatus.REFERRED_TO_SIU and decision_type == DecisionType.APPROVE:
        open_case = db.scalar(select(SIUCase).where(SIUCase.claim_id == claim.id, SIUCase.closed_at.is_(None)))
        if open_case is not None:
            raise Conflict("SIU_CASE_OPEN", "Wait for the SIU outcome before approving", "Tunggu hasil SIU sebelum menyetujui")
    if db.scalar(select(Decision).where(Decision.claim_id == claim.id, Decision.status == DecisionStatus.PENDING_APPROVAL)):
        raise Conflict("DECISION_PENDING", "A decision is already waiting for approval", "Keputusan sedang menunggu persetujuan")

    rec = _current_rec(db, claim)
    role = _role_of(principal)
    if decision_type == DecisionType.APPROVE:
        if amount_approved is None or amount_approved < 0:
            raise Invalid("AMOUNT_REQUIRED", "Approved amount is required", "Jumlah disetujui wajib diisi")
        if claim.policy is not None:
            cap = claim.policy.tpl_limit if claim.claim_type == "MOTOR_TPL" and claim.policy.tpl_limit else claim.policy.sum_insured
            if cap and amount_approved > cap:
                raise Invalid("AMOUNT_ABOVE_LIMIT", "Approved amount exceeds the sum insured / limit", "Jumlah melebihi harga pertanggungan / limit")
    if decision_type == DecisionType.REQUEST_INFO and not (requested_items or (notes or "").strip()):
        raise Invalid("ITEMS_REQUIRED", "List the documents or information requested", "Sebutkan dokumen/informasi yang diminta")

    agrees = None
    if rec is not None:
        implied = RECOMMENDATION_IMPLIES.get(RecommendationStatus(rec.status), set())
        agrees = decision_type in implied if decision_type != DecisionType.ESCALATE else None
    decision = Decision(
        claim_id=claim.id, recommendation_id=rec.id if rec else None, decision_type=decision_type, reason_code=reason_code,
        notes=notes, amount_approved=amount_approved if decision_type == DecisionType.APPROVE else None,
        decided_by_user_id=principal.user_id, decided_role=role, status=DecisionStatus.FINAL,
        recommendation_status=rec.status if rec else None, recommendation_confidence=rec.confidence if rec else None,
        recommendation_raw_confidence=rec.raw_confidence if rec else None, agrees_with_recommendation=agrees,
        requested_items=requested_items or [],
    )
    db.add(decision)
    db.flush()

    if decision_type == DecisionType.APPROVE:
        user = db.get(User, principal.user_id)
        authority = user_authority(db, user) if user else 0
        if authority is not None and amount_approved > authority:
            decision.status = DecisionStatus.PENDING_APPROVAL
            decision.required_approval_role = approval_role_for(db, amount_approved)
            if APPROVAL_RANK.get(Role(decision.required_approval_role), 3) <= APPROVAL_RANK.get(Role(role), 0):
                decision.required_approval_role = Role.COMMITTEE.value if role == Role.SUPERVISOR else Role.SUPERVISOR.value
            set_status(db, claim, ClaimStatus.PENDING_APPROVAL, principal, "above authority")
            webhooks.emit(db, "claim.decision_pending", claim)
        else:
            _finalize(db, claim, decision, principal)
    elif decision_type == DecisionType.DECLINE:
        decision.status = DecisionStatus.PENDING_APPROVAL
        decision.required_approval_role = Role.SUPERVISOR.value  # four-eyes: never the same person
        set_status(db, claim, ClaimStatus.PENDING_APPROVAL, principal, "decline requires supervisor sign-off")
        webhooks.emit(db, "claim.decision_pending", claim)
    elif decision_type == DecisionType.REQUEST_INFO:
        set_status(db, claim, ClaimStatus.INFO_REQUESTED, principal, "officer requested information")
        from app.services.messages import draft_message

        draft_message(db, claim, "MISSING_DOCUMENTS", principal, items=requested_items or [], note=notes)
        webhooks.emit(db, "claim.info_requested", claim)
    elif decision_type == DecisionType.REFER_TO_INVESTIGATION:
        case = db.scalar(select(SIUCase).where(SIUCase.claim_id == claim.id, SIUCase.closed_at.is_(None)))
        if case is None:
            from app.models import Flag

            codes = [f.code for f in db.scalars(select(Flag).where(Flag.claim_id == claim.id, Flag.is_current.is_(True)))]
            db.add(SIUCase(claim_id=claim.id, referred_by_user_id=principal.user_id, reason_codes=codes, notes=notes))
        set_status(db, claim, ClaimStatus.REFERRED_TO_SIU, principal, "referred to SIU")
        webhooks.emit(db, "claim.referred", claim)
    elif decision_type == DecisionType.ESCALATE:
        decision.status = DecisionStatus.PENDING_APPROVAL
        decision.required_approval_role = Role.COMMITTEE.value if role == Role.SUPERVISOR else Role.SUPERVISOR.value
        set_status(db, claim, ClaimStatus.PENDING_APPROVAL, principal, "escalated")
    if claim.first_opened_at is None:
        claim.first_opened_at = utcnow()
    calibrator.invalidate()
    audit(db, principal, "DECISION", claim_id=claim.id, entity_type="decision", entity_id=decision.id,
          details={"type": decision_type, "reason": reason_code, "amount": amount_approved, "status": decision.status,
                   "agrees": agrees, "recommendation": rec.status if rec else None})
    return decision


def review_pending(db: Session, principal: Principal, decision_id: str, approve: bool, note: str | None = None,
                   amount_override: int | None = None) -> Decision:
    decision = db.get(Decision, decision_id)
    if decision is None:
        raise NotFound("DECISION_NOT_FOUND", "Decision not found")
    if decision.status != DecisionStatus.PENDING_APPROVAL:
        raise Conflict("NOT_PENDING", "This decision is not waiting for approval")
    if decision.decided_by_user_id == principal.user_id:
        raise Forbidden("FOUR_EYES", "You cannot approve your own decision", "Anda tidak dapat menyetujui keputusan sendiri")
    required = Role(decision.required_approval_role or Role.SUPERVISOR.value)
    my_rank = max((APPROVAL_RANK.get(Role(r), 0) for r in principal.roles if r in APPROVAL_RANK), default=0)
    if my_rank < APPROVAL_RANK.get(required, 2):
        raise Forbidden("INSUFFICIENT_AUTHORITY", f"Requires {required.value} sign-off", f"Memerlukan persetujuan {required.value}")
    claim = db.get(Claim, decision.claim_id)
    if not approve and not (note or "").strip():
        raise Invalid("NOTE_REQUIRED", "Explain why the decision is sent back", "Jelaskan alasan keputusan dikembalikan")
    if approve and decision.decision_type == DecisionType.APPROVE:
        amount = amount_override if amount_override is not None else decision.amount_approved
        user = db.get(User, principal.user_id)
        authority = user_authority(db, user) if user else 0
        if authority is not None and amount > authority:
            raise Forbidden("INSUFFICIENT_AUTHORITY", "Amount exceeds your approval authority", "Jumlah melebihi wewenang Anda")
        decision.amount_approved = amount
    decision.approved_by_user_id = principal.user_id
    decision.approval_note = note
    decision.approved_at = utcnow()
    if approve:
        decision.status = DecisionStatus.APPROVED
        if decision.decision_type in (DecisionType.APPROVE, DecisionType.DECLINE):
            _finalize(db, claim, decision, principal)
        else:  # escalation acknowledged: back to review with guidance
            set_status(db, claim, ClaimStatus.IN_REVIEW, principal, "escalation answered")
    else:
        decision.status = DecisionStatus.REJECTED
        set_status(db, claim, ClaimStatus.IN_REVIEW, principal, "sent back by approver")
    audit(db, principal, "DECISION_REVIEWED", claim_id=claim.id, entity_type="decision", entity_id=decision.id,
          details={"approved": approve, "note": note, "required_role": required.value})
    return decision


def open_claim_for_review(db: Session, principal: Principal, claim: Claim) -> None:
    """Officer opens / picks up a claim: TRIAGED -> IN_REVIEW, assignment when unassigned."""
    if claim.status == ClaimStatus.TRIAGED and principal.has(Role.OFFICER, Role.SUPERVISOR, Role.COMMITTEE):
        set_status(db, claim, ClaimStatus.IN_REVIEW, principal, "opened by reviewer")
        if claim.assigned_to_user_id is None:
            claim.assigned_to_user_id = principal.user_id
            claim.assigned_at = utcnow()
    if claim.first_opened_at is None and principal.has(Role.OFFICER, Role.SUPERVISOR, Role.COMMITTEE):
        claim.first_opened_at = utcnow()  # officer handling-time metric: SIU / surveyor / admin views do not count


def assign(db: Session, principal: Principal, claim: Claim, user_id: str | None) -> Claim:
    target = db.get(User, user_id) if user_id else db.get(User, principal.user_id)
    if target is None or not target.active or not {Role.OFFICER, Role.SUPERVISOR, Role.COMMITTEE} & set(target.roles or []):
        raise Invalid("INVALID_ASSIGNEE", "Assignee must be an active officer or supervisor")
    if target.id != principal.user_id and not principal.has(Role.SUPERVISOR, Role.ADMIN, Role.COMMITTEE):
        raise Forbidden("FORBIDDEN", "Only supervisors can assign claims to others")
    claim.assigned_to_user_id = target.id
    claim.assigned_at = utcnow()
    audit(db, principal, "CLAIM_ASSIGNED", claim_id=claim.id, entity_type="claim", entity_id=claim.id, details={"to": target.username})
    return claim


def siu_update(db: Session, principal: Principal, case: SIUCase, status: str, outcome_note: str | None, leakage_amount: int | None,
               assigned_to: str | None = None) -> SIUCase:
    from app.enums import SIU_CLOSED, SIUStatus

    if status not in {s.value for s in SIUStatus}:
        raise Invalid("INVALID_STATUS", "Unknown SIU status")
    claim = db.get(Claim, case.claim_id)
    case.status = status
    if assigned_to:
        case.assigned_to_user_id = assigned_to
    if outcome_note:
        case.outcome_note = outcome_note
    if leakage_amount is not None:
        case.leakage_amount = leakage_amount
    if status in {s.value for s in SIU_CLOSED}:
        case.closed_at = utcnow()
        from app.models import Flag

        flag_status = "DISMISSED" if status == SIUStatus.CLEARED else "CONFIRMED"
        for f in db.scalars(select(Flag).where(Flag.claim_id == claim.id, Flag.is_current.is_(True), Flag.status == "OPEN")):
            f.status = flag_status
            f.reviewed_by_user_id = principal.user_id
            f.reviewed_at = utcnow()
            f.review_note = f"SIU outcome: {status}"
        if claim.status == ClaimStatus.REFERRED_TO_SIU:
            set_status(db, claim, ClaimStatus.IN_REVIEW, principal, f"SIU outcome {status}")
    audit(db, principal, "SIU_CASE_UPDATED", claim_id=claim.id, entity_type="siu_case", entity_id=case.id,
          details={"status": status, "leakage": leakage_amount})
    return case


def decision_view(d: Decision, users: dict[str, Any] | None = None) -> dict[str, Any]:
    users = users or {}
    return {
        "id": d.id, "claim_id": d.claim_id, "decision_type": d.decision_type, "reason_code": d.reason_code,
        "reason_label": DECISION_REASONS.get(d.reason_code, {}).get("label"), "notes": d.notes, "amount_approved": d.amount_approved,
        "status": d.status, "required_approval_role": d.required_approval_role, "decided_by": users.get(d.decided_by_user_id),
        "decided_role": d.decided_role, "approved_by": users.get(d.approved_by_user_id), "approval_note": d.approval_note,
        "approved_at": d.approved_at, "agrees_with_recommendation": d.agrees_with_recommendation,
        "recommendation_status": d.recommendation_status, "requested_items": d.requested_items, "created_at": d.created_at,
    }
