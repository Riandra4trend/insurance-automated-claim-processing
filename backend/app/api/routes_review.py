"""Review workbench (CL-FR-80..83): fields, pages, damage, decisions, queues, SIU, messages, surveys."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import client_ip, limit_offset, schedule_pipeline
from app.api.schemas import (
    AssignIn,
    DamageIn,
    DamagePatch,
    DecisionIn,
    DecisionReviewIn,
    FieldReviewIn,
    FlagReviewIn,
    MessageDraftIn,
    MessageSendIn,
    ReclassifyIn,
    SiuCaseIn,
    SiuUpdateIn,
    SurveyCompleteIn,
    SurveyIn,
)
from app.api.views import claim_summary, field_view, finding_view, page_view, party_view, user_names
from app.db import get_db, utcnow
from app.enums import ClaimStatus, DecisionStatus, DocType, FieldStatus, Role, SurveyStatus
from app.extract.fields import normalize_value
from app.extract.specs import spec_for
from app.models import (
    AuditEvent,
    Claim,
    DamageFinding,
    Decision,
    ExtractedField,
    FieldCorrection,
    Flag,
    MessageDraft,
    Page,
    Party,
    SIUCase,
    SurveyAssignment,
)
from app.security.auth import DECIDERS, STAFF, Principal, require
from app.services import claims as claim_svc
from app.services import decisions as decision_svc
from app.services import messages as message_svc
from app.services import surveys as survey_svc
from app.services.audit import audit
from app.services.errors import Conflict, Invalid, NotFound
from app.services.graph import claim_graph

router = APIRouter(tags=["review"])
REVIEWERS = (Role.OFFICER.value, Role.SUPERVISOR.value, Role.COMMITTEE.value, Role.SIU.value, Role.ADMIN.value)


def _claim(db: Session, claim_id: str) -> Claim:
    return claim_svc.get_claim(db, claim_id)


# ------------------------------------------------------------------------------------------------ pages & fields
@router.get("/pages/{page_id}")
def page_detail(page_id: str, principal: Principal = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    page = db.get(Page, page_id)
    if page is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "page not found")
    audit(db, principal, "VIEW_PAGE_TEXT", claim_id=page.claim_id, entity_type="page", entity_id=page.id)
    db.commit()
    return {**page_view(page, principal), "ocr_lines": page.ocr_lines or [], "class_scores": page.class_scores}


@router.patch("/fields/{field_id}")
def review_field(field_id: str, body: FieldReviewIn, principal: Principal = Depends(require(*REVIEWERS)), db: Session = Depends(get_db)):
    """Accept or correct an extracted value. Corrections are logged as training data (CL-FR-23)."""
    f = db.get(ExtractedField, field_id)
    if f is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "field not found")
    claim = _claim(db, f.claim_id)
    if claim.status in ("APPROVED", "DECLINED", "CLOSED", "WITHDRAWN"):
        raise Conflict("CLAIM_CLOSED", "The claim is closed")
    if body.action == "accept":
        if f.value in (None, "", []):
            raise Invalid("NOTHING_TO_ACCEPT", "The field has no value to accept; correct it instead")
        f.status = FieldStatus.ACCEPTED
    else:
        spec = next((s for s in spec_for(f.doc_type) if s.name == f.field_name), None)
        norm = normalize_value(spec.kind if spec else "text", body.value)
        if spec and spec.kind not in ("text", "line_items", "extensions") and not norm.valid and body.value not in (None, ""):
            raise Invalid("INVALID_VALUE", f"'{body.value}' is not a valid {spec.kind}", f"'{body.value}' bukan {spec.kind} yang valid", codes=norm.codes)
        db.add(FieldCorrection(field_id=f.id, claim_id=f.claim_id, document_id=f.document_id, page_id=f.page_id, doc_type=f.doc_type,
                               field_name=f.field_name, old_value=f.value, new_value=norm.value if body.value not in (None, "") else None,
                               old_confidence=f.confidence, old_source=f.source, bbox=f.bbox, corrected_by_user_id=principal.user_id))
        f.value = norm.value if body.value not in (None, "") else None
        f.status = FieldStatus.CORRECTED
        f.source = "OFFICER"
        f.validation = {"valid": norm.valid, "codes": norm.codes, **norm.details, "note": body.note}
    f.confidence = 1.0
    f.reviewed_by_user_id = principal.user_id
    f.reviewed_at = utcnow()
    audit(db, principal, "FIELD_" + body.action.upper(), claim_id=claim.id, entity_type="field", entity_id=f.id,
          details={"field": f.field_name, "doc_type": f.doc_type})
    schedule_pipeline(db, claim, "field_reviewed", priority=2)
    db.commit()
    return field_view(f)


@router.post("/pages/{page_id}/classification")
def reclassify(page_id: str, body: ReclassifyIn, principal: Principal = Depends(require(*REVIEWERS)), db: Session = Depends(get_db)):
    if body.doc_type not in {d.value for d in DocType}:
        raise Invalid("INVALID_DOC_TYPE", "Unknown document type")
    page = db.get(Page, page_id)
    if page is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "page not found")
    claim = _claim(db, page.claim_id)
    old = page.page_class
    page.page_class, page.class_confidence, page.class_source = body.doc_type, 1.0, "officer"
    page.is_photo = body.doc_type in ("DAMAGE_PHOTO", "SCENE_PHOTO")
    page.steps_done = sorted(set(page.steps_done or []) - {"damage"})
    audit(db, principal, "PAGE_RECLASSIFIED", claim_id=claim.id, entity_type="page", entity_id=page.id, details={"from": old, "to": body.doc_type})
    schedule_pipeline(db, claim, "page_reclassified", priority=2)
    db.commit()
    return page_view(page, principal)


@router.get("/claims/{claim_id}/pii")
def reveal_pii(claim_id: str, request: Request, principal: Principal = Depends(require(*REVIEWERS)), db: Session = Depends(get_db)):
    claim = _claim(db, claim_id)
    party = db.get(Party, claim.claimant_party_id) if claim.claimant_party_id else None
    audit(db, principal, "PII_REVEALED", claim_id=claim.id, entity_type="party", entity_id=party.id if party else None, ip=client_ip(request))
    db.commit()
    return party_view(party, reveal=True)


# ------------------------------------------------------------------------------------------------ damage
@router.post("/claims/{claim_id}/damage", status_code=201)
def add_damage(claim_id: str, body: DamageIn, principal: Principal = Depends(require(Role.OFFICER, Role.SUPERVISOR, Role.SURVEYOR)), db: Session = Depends(get_db)):
    claim = _claim(db, claim_id)
    source = "SURVEYOR" if principal.has(Role.SURVEYOR) and not principal.has(Role.OFFICER, Role.SUPERVISOR) else "OFFICER"
    f = survey_svc.add_finding(db, principal, claim, body.model_dump(exclude_none=True), source)
    schedule_pipeline(db, claim, "damage_added", priority=2)
    db.commit()
    return finding_view(f)


@router.patch("/damage/{finding_id}")
def patch_damage(finding_id: str, body: DamagePatch, principal: Principal = Depends(require(Role.OFFICER, Role.SUPERVISOR, Role.SURVEYOR)), db: Session = Depends(get_db)):
    f = db.get(DamageFinding, finding_id)
    if f is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "finding not found")
    claim = _claim(db, f.claim_id)
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(f, k, v)
    audit(db, principal, "DAMAGE_FINDING_UPDATED", claim_id=claim.id, entity_type="damage", entity_id=f.id, details=changes)
    schedule_pipeline(db, claim, "damage_updated", priority=2)
    db.commit()
    return finding_view(f)


@router.post("/claims/{claim_id}/rerun")
def rerun(claim_id: str, principal: Principal = Depends(require(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN)), db: Session = Depends(get_db)):
    claim = _claim(db, claim_id)
    if claim.status in ("APPROVED", "DECLINED", "CLOSED", "WITHDRAWN"):
        raise Conflict("CLAIM_CLOSED", "The claim is closed")
    schedule_pipeline(db, claim, "manual_rerun", priority=3)
    audit(db, principal, "PIPELINE_RERUN", claim_id=claim.id)
    db.commit()
    return {"queued": True}


# ------------------------------------------------------------------------------------------------ decisions
@router.post("/claims/{claim_id}/decisions", status_code=201)
def decide(claim_id: str, body: DecisionIn, principal: Principal = Depends(require(*DECIDERS)), db: Session = Depends(get_db)):
    claim = _claim(db, claim_id)
    d = decision_svc.decide(db, principal, claim, body.decision_type, body.reason_code, body.notes, body.amount_approved, body.requested_items)
    db.commit()
    return {"decision": decision_svc.decision_view(d, user_names(db, {d.decided_by_user_id})), "claim": claim_summary(claim)}


@router.post("/decisions/{decision_id}/review")
def review_decision(decision_id: str, body: DecisionReviewIn, principal: Principal = Depends(require(Role.SUPERVISOR, Role.COMMITTEE)), db: Session = Depends(get_db)):
    d = decision_svc.review_pending(db, principal, decision_id, body.approve, body.note, body.amount_override)
    db.commit()
    return decision_svc.decision_view(d, user_names(db, {d.decided_by_user_id, d.approved_by_user_id}))


@router.post("/claims/{claim_id}/assign")
def assign(claim_id: str, body: AssignIn, principal: Principal = Depends(require(*DECIDERS, Role.ADMIN)), db: Session = Depends(get_db)):
    claim = _claim(db, claim_id)
    decision_svc.assign(db, principal, claim, body.user_id)
    db.commit()
    return claim_summary(claim, user_names(db, {claim.assigned_to_user_id}))


@router.post("/flags/{flag_id}/review")
def review_flag(flag_id: str, body: FlagReviewIn, principal: Principal = Depends(require(Role.SIU, Role.SUPERVISOR)), db: Session = Depends(get_db)):
    f = db.get(Flag, flag_id)
    if f is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "flag not found")
    if body.status == "DISMISSED" and not (body.note or "").strip():
        raise Invalid("NOTE_REQUIRED", "Explain why the flag is dismissed")
    now = utcnow()
    f.status, f.review_note, f.reviewed_by_user_id, f.reviewed_at = body.status, body.note, principal.user_id, now
    if not f.is_current:  # the row was superseded by a newer run while the reviewer looked at it
        for current in db.scalars(select(Flag).where(Flag.claim_id == f.claim_id, Flag.is_current.is_(True), Flag.code == f.code)):
            current.status, current.review_note, current.reviewed_by_user_id, current.reviewed_at = body.status, body.note, principal.user_id, now
    claim = _claim(db, f.claim_id)
    audit(db, principal, "FLAG_REVIEWED", claim_id=claim.id, entity_type="flag", entity_id=f.id, details={"status": body.status, "code": f.code})
    schedule_pipeline(db, claim, "flag_reviewed", priority=2)
    db.commit()
    return {"id": f.id, "status": f.status}


# ------------------------------------------------------------------------------------------------ queues
@router.get("/queues/{name}")
def queue(name: str, principal: Principal = Depends(require(*STAFF)), db: Session = Depends(get_db),
          scope: str = Query(default="mine"), limit: int = 100, offset: int = 0):
    limit, offset = limit_offset(limit, offset)
    stmt = select(Claim).where(Claim.is_historical.is_(False))
    if name == "officer":
        stmt = stmt.where(Claim.status.in_(["TRIAGED", "IN_REVIEW", "AWAITING_DOCUMENTS", "INFO_REQUESTED", "REFERRED_TO_SIU", "PROCESSING", "SUBMITTED"]))
        if scope == "mine":
            stmt = stmt.where(Claim.assigned_to_user_id == principal.user_id)
        elif scope == "unassigned":
            stmt = stmt.where(Claim.assigned_to_user_id.is_(None))
    elif name == "approvals":
        pending = select(Decision.claim_id).where(Decision.status == DecisionStatus.PENDING_APPROVAL)
        stmt = stmt.where(Claim.id.in_(pending))
    elif name == "siu":
        flagged = select(Flag.claim_id).where(Flag.is_current.is_(True), Flag.status == "OPEN")
        stmt = stmt.where((Claim.status == ClaimStatus.REFERRED_TO_SIU) | (Claim.recommendation_status == "REFER_TO_INVESTIGATION")
                          | (Claim.id.in_(flagged) & (Claim.fraud_score >= 30)))
        stmt = stmt.where(Claim.status.not_in(["WITHDRAWN", "DRAFT"]))
    elif name == "surveyor":
        mine = select(SurveyAssignment.claim_id).where(SurveyAssignment.surveyor_user_id == principal.user_id, SurveyAssignment.status == SurveyStatus.ASSIGNED)
        stmt = stmt.where(Claim.id.in_(mine))
    elif name == "audit-sample":
        stmt = stmt.where(Claim.audit_sample.is_(True))
    elif name == "manual":
        stmt = stmt.where(Claim.pipeline_status == "FAILED")
    else:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown queue")
    rows = db.scalars(stmt.order_by(Claim.sla_breached.desc(), Claim.priority_score.desc(), Claim.sla_due_at).limit(limit).offset(offset)).all()
    names = user_names(db, {c.assigned_to_user_id for c in rows})
    items = [claim_summary(c, names) for c in rows]
    if name == "approvals":
        pend = {d.claim_id: d for d in db.scalars(select(Decision).where(Decision.status == DecisionStatus.PENDING_APPROVAL))}
        decider_names = user_names(db, {d.decided_by_user_id for d in pend.values()})
        for item in items:
            d = pend.get(item["id"])
            item["pending_decision"] = decision_svc.decision_view(d, decider_names) if d else None
    return {"items": items, "limit": limit, "offset": offset}


# ------------------------------------------------------------------------------------------------ SIU
@router.post("/claims/{claim_id}/siu-case", status_code=201)
def open_siu_case(claim_id: str, body: SiuCaseIn, principal: Principal = Depends(require(Role.SIU, Role.SUPERVISOR)), db: Session = Depends(get_db)):
    claim = _claim(db, claim_id)
    if db.scalar(select(SIUCase).where(SIUCase.claim_id == claim.id, SIUCase.closed_at.is_(None))):
        raise Conflict("CASE_OPEN", "An SIU case is already open")
    codes = [f.code for f in db.scalars(select(Flag).where(Flag.claim_id == claim.id, Flag.is_current.is_(True)))]
    case = SIUCase(claim_id=claim.id, referred_by_user_id=principal.user_id, assigned_to_user_id=principal.user_id if principal.has(Role.SIU) else None,
                   reason_codes=codes, notes=body.notes, status="INVESTIGATING")
    db.add(case)
    if claim.status in ("TRIAGED", "IN_REVIEW", "AWAITING_DOCUMENTS", "INFO_REQUESTED"):
        from app.services.claim_state import set_status

        set_status(db, claim, ClaimStatus.REFERRED_TO_SIU, principal, "SIU picked up the claim")
    audit(db, principal, "SIU_CASE_OPENED", claim_id=claim.id, entity_type="siu_case")
    db.commit()
    return {"id": case.id, "status": case.status}


@router.patch("/siu-cases/{case_id}")
def update_siu_case(case_id: str, body: SiuUpdateIn, principal: Principal = Depends(require(Role.SIU)), db: Session = Depends(get_db)):
    case = db.get(SIUCase, case_id)
    if case is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "case not found")
    decision_svc.siu_update(db, principal, case, body.status, body.outcome_note, body.leakage_amount, body.assigned_to_user_id)
    claim = db.get(Claim, case.claim_id)
    schedule_pipeline(db, claim, "siu_outcome", priority=2)
    db.commit()
    return {"id": case.id, "status": case.status, "closed_at": case.closed_at}


@router.get("/claims/{claim_id}/graph")
def graph(claim_id: str, hops: int = Query(default=2, ge=1, le=3), principal: Principal = Depends(require(Role.SIU, Role.SUPERVISOR, Role.OFFICER)),
          db: Session = Depends(get_db)):
    claim = _claim(db, claim_id)
    audit(db, principal, "VIEW_LINK_GRAPH", claim_id=claim.id)
    db.commit()
    return claim_graph(db, claim, hops=hops)


@router.get("/claims/{claim_id}/timeline")
def timeline(claim_id: str, principal: Principal = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    claim = _claim(db, claim_id)
    events = db.scalars(select(AuditEvent).where(AuditEvent.claim_id == claim.id, AuditEvent.action.not_in(["VIEW_PAGE", "VIEW_CLAIM"]))
                        .order_by(AuditEvent.at)).all()
    from app.models import PipelineRun

    runs = db.scalars(select(PipelineRun).where(PipelineRun.claim_id == claim.id).order_by(PipelineRun.started_at)).all()
    return {
        "events": [{"at": e.at, "action": e.action, "actor": e.actor_username or "system", "details": e.details} for e in events],
        "pipeline_runs": [{"id": r.id, "kind": r.kind, "trigger": r.trigger, "status": r.status, "started_at": r.started_at,
                           "duration_ms": r.duration_ms, "steps": r.steps, "rule_versions": r.rule_versions, "model_versions": r.model_versions,
                           "error": (r.error or "")[-500:] or None} for r in runs],
        "incident_date": claim.incident_date, "submitted_at": claim.submitted_at,
    }


# ------------------------------------------------------------------------------------------------ messages
@router.post("/claims/{claim_id}/messages", status_code=201)
def create_message(claim_id: str, body: MessageDraftIn, principal: Principal = Depends(require(*DECIDERS)), db: Session = Depends(get_db)):
    claim = _claim(db, claim_id)
    items = body.items
    if items is None and body.kind in ("MISSING_DOCUMENTS", "RETAKE_REQUEST"):
        from app.services.checklist import missing_items, retake_items

        cl = claim.checklist_status or {"items": []}
        items = [i["label"] for i in (missing_items(cl) if body.kind == "MISSING_DOCUMENTS" else retake_items(cl))]
    if body.kind == "DECLINE_EXPLANATION" and items is None:
        from app.i18n import code_text
        from app.models import Check

        items = [code_text(c.code, c.params)["message"] for c in db.scalars(select(Check).where(
            Check.claim_id == claim.id, Check.is_current.is_(True), Check.hard.is_(True), Check.status == "FAIL"))]
    d = message_svc.draft_message(db, claim, body.kind, principal, items=items or [], note=body.note)
    db.commit()
    return {"id": d.id, "kind": d.kind, "subject": d.subject, "body": d.body, "source": d.source, "status": d.status}


@router.post("/messages/{message_id}/send")
def send_message(message_id: str, body: MessageSendIn, principal: Principal = Depends(require(*DECIDERS)), db: Session = Depends(get_db)):
    d = db.get(MessageDraft, message_id)
    if d is None:
        raise NotFound("MESSAGE_NOT_FOUND", "Message not found")
    message_svc.send_message(db, principal, d, body.subject, body.body)
    db.commit()
    return {"id": d.id, "status": d.status, "sent_at": d.sent_at}


@router.post("/messages/{message_id}/discard")
def discard_message(message_id: str, principal: Principal = Depends(require(*DECIDERS)), db: Session = Depends(get_db)):
    d = db.get(MessageDraft, message_id)
    if d is None:
        raise NotFound("MESSAGE_NOT_FOUND", "Message not found")
    message_svc.discard_message(db, principal, d)
    db.commit()
    return {"id": d.id, "status": d.status}


# ------------------------------------------------------------------------------------------------ surveys
@router.get("/users/surveyors")
def list_surveyors(principal: Principal = Depends(require(*DECIDERS)), db: Session = Depends(get_db)):
    """Active surveyors with their open workload (for the assignment dialog; no personal data)."""
    from app.models import User

    users = [u for u in db.scalars(select(User).where(User.active.is_(True)).order_by(User.full_name)) if Role.SURVEYOR in (u.roles or [])]
    open_counts = {u.id: len(db.scalars(select(SurveyAssignment.id).where(SurveyAssignment.surveyor_user_id == u.id,
                                                                         SurveyAssignment.status == SurveyStatus.ASSIGNED)).all()) for u in users}
    return {"items": [{"id": u.id, "full_name": u.full_name, "region": u.region, "open_surveys": open_counts[u.id]} for u in users]}


@router.post("/claims/{claim_id}/surveys", status_code=201)
def create_survey(claim_id: str, body: SurveyIn, principal: Principal = Depends(require(*DECIDERS)), db: Session = Depends(get_db)):
    claim = _claim(db, claim_id)
    a = survey_svc.assign_surveyor(db, principal, claim, body.surveyor_user_id, body.reason, body.due_hours)
    db.commit()
    return {"id": a.id, "status": a.status, "due_at": a.due_at, "surveyor_user_id": a.surveyor_user_id}


@router.get("/surveys")
def my_surveys(principal: Principal = Depends(require(Role.SURVEYOR, Role.SUPERVISOR)), db: Session = Depends(get_db)):
    stmt = select(SurveyAssignment).order_by(SurveyAssignment.due_at)
    if not principal.has(Role.SUPERVISOR):
        stmt = stmt.where(SurveyAssignment.surveyor_user_id == principal.user_id)
    rows = db.scalars(stmt.limit(200)).all()
    claims = {c.id: c for c in db.scalars(select(Claim).where(Claim.id.in_([r.claim_id for r in rows] or [""])))}
    return {"items": [{"id": r.id, "claim": claim_summary(claims[r.claim_id]) if r.claim_id in claims else None, "reason": r.reason,
                       "status": r.status, "due_at": r.due_at, "report": r.report, "completed_at": r.completed_at} for r in rows]}


@router.post("/surveys/{survey_id}/complete")
def complete_survey(survey_id: str, body: SurveyCompleteIn, principal: Principal = Depends(require(Role.SURVEYOR, Role.SUPERVISOR)), db: Session = Depends(get_db)):
    a = db.get(SurveyAssignment, survey_id)
    if a is None:
        raise NotFound("SURVEY_NOT_FOUND", "Survey not found")
    report = body.model_dump()
    report["findings"] = [f.model_dump(exclude_none=True) for f in body.findings]
    survey_svc.complete_survey(db, principal, a, report)
    claim = db.get(Claim, a.claim_id)
    schedule_pipeline(db, claim, "survey_completed", priority=2)
    db.commit()
    return {"id": a.id, "status": a.status}

