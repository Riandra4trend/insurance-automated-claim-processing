"""JSON views. Personal data is masked in staff views by default; revealing it is a separate, audited call.
The policyholder view never exposes internal checks, fraud flags or the recommendation."""
from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.damage.taxonomy import DAMAGE_TYPE_LABELS, PARTS
from app.enums import ClaimStatus, Role
from app.i18n import CLAIM_STATUS_LABELS, DOC_TYPES, FIELD_LABELS, PHOTO_SLOTS, RECOMMENDATION_TITLES, code_text
from app.models import (
    AuditEvent,
    Check,
    Claim,
    DamageFinding,
    Decision,
    Document,
    ExtractedField,
    Flag,
    MessageDraft,
    Page,
    Party,
    Policy,
    Recommendation,
    SIUCase,
    SurveyAssignment,
    UploadedFile,
    User,
)
from app.security.auth import Principal
from app.security.crypto import mask_tail
from app.security.signing import signed_media_url
from app.services.decisions import decision_view
from app.services.uploads import quality_messages, _item_label


def user_names(db: Session, ids: set[str | None]) -> dict[str, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(ids)))}


def party_view(party: Party | None, reveal: bool = False) -> dict[str, Any] | None:
    if party is None:
        return None
    m = (lambda v: v) if reveal else (lambda v: mask_tail(v))  # noqa: E731
    return {"id": party.id, "kind": party.kind, "name": party.name, "nik": m(party.nik), "phone": m(party.phone),
            "email": party.email if reveal else (mask_tail(party.email.split("@")[0], 2) + "@" + party.email.split("@")[1] if party.email and "@" in party.email else None),
            "bank_name": party.bank_name, "bank_account": m(party.bank_account), "bank_account_holder": party.bank_account_holder,
            "address": party.address if reveal else (party.address[:12] + "…" if party.address else None), "masked": not reveal}


def claim_summary(c: Claim, users: dict[str, str] | None = None) -> dict[str, Any]:
    users = users or {}
    return {
        "id": c.id, "claim_number": c.claim_number, "claim_type": c.claim_type, "status": c.status,
        "status_label": CLAIM_STATUS_LABELS.get(c.status), "channel": c.channel, "policy_number": c.policy_number,
        "incident_date": c.incident_date, "peril": c.peril, "submitted_at": c.submitted_at, "created_at": c.created_at,
        "recommendation_status": c.recommendation_status, "recommendation_title": RECOMMENDATION_TITLES.get(c.recommendation_status or ""),
        "recommendation_confidence": c.recommendation_confidence, "fraud_score": c.fraud_score,
        "damage_low": c.damage_low, "damage_high": c.damage_high, "net_payable_low": c.net_payable_low, "net_payable_high": c.net_payable_high,
        "queue": c.queue, "priority_score": c.priority_score, "sla_due_at": c.sla_due_at, "sla_paused": c.sla_paused_at is not None,
        "sla_breached": c.sla_breached, "assigned_to": users.get(c.assigned_to_user_id or ""), "assigned_to_user_id": c.assigned_to_user_id,
        "approval_role_required": c.approval_role_required, "pipeline_status": c.pipeline_status, "audit_sample": c.audit_sample,
        "data_class": c.data_class, "approved_amount": c.approved_amount,
    }


def customer_summary(c: Claim) -> dict[str, Any]:
    """Claim list entry for policyholders: no recommendation, scores, queues or staff names."""
    checklist = (c.checklist_status or {}).get("summary") or {}
    waiting = c.status in ("DRAFT", "AWAITING_DOCUMENTS", "INFO_REQUESTED")
    return {
        "id": c.id, "claim_number": c.claim_number, "claim_type": c.claim_type, "status": c.status,
        "status_label": CLAIM_STATUS_LABELS.get(c.status), "policy_number": c.policy_number, "incident_date": c.incident_date,
        "peril": c.peril, "submitted_at": c.submitted_at, "created_at": c.created_at,
        "approved_amount": c.approved_amount if c.status in (ClaimStatus.APPROVED, ClaimStatus.CLOSED) else None,
        "action_needed": waiting and bool(checklist.get("missing_required") or checklist.get("needs_retake") or c.status == "DRAFT"),
        "missing_required": checklist.get("missing_required", 0), "needs_retake": checklist.get("needs_retake", 0),
    }


def file_view(f: UploadedFile, principal: Principal) -> dict[str, Any]:
    label = _item_label(f.declared_type, f.declared_slot)
    return {
        "id": f.id, "filename": f.original_filename, "kind": f.kind, "size_bytes": f.size_bytes, "page_count": f.page_count,
        "declared_type": f.declared_type, "declared_slot": f.declared_slot, "status": f.status, "uploaded_at": f.uploaded_at,
        "needs_retake": f.needs_retake and not f.retake_dismissed, "retake_dismissed": f.retake_dismissed,
        "quality_issues": quality_messages((f.quality or {}).get("issues", []), label),
        "processing_error": f.processing_error if principal.is_staff else None,
        "download_url": signed_media_url("file", f.id, principal.user_id),
        "superseded_by_file_id": f.superseded_by_file_id,
    }


def page_view(p: Page, principal: Principal) -> dict[str, Any]:
    return {
        "id": p.id, "file_id": p.file_id, "document_id": p.document_id, "page_index": p.page_index, "width": p.width, "height": p.height,
        "image_url": signed_media_url("page", p.id, principal.user_id) if p.image_key else None,
        "page_class": p.page_class, "class_confidence": p.class_confidence, "class_source": p.class_source, "is_photo": p.is_photo,
        "ocr_engine": p.ocr_engine, "ocr_confidence": p.ocr_confidence, "readable": p.readable, "needs_retake": p.needs_retake,
        "quality": p.quality, "viewpoint": p.viewpoint, "viewpoint_confidence": p.viewpoint_confidence, "viewpoint_source": p.viewpoint_source,
        "vehicle_detected": p.vehicle_detected, "vehicle_bbox": p.vehicle_bbox, "dominant_color": p.dominant_color,
        "plate_text": p.plate_text, "plate_confidence": p.plate_confidence, "chassis_text": p.chassis_text,
        "exif": {k: v for k, v in (p.exif or {}).items() if k in ("present", "datetime_original", "make", "model", "software", "gps", "edited", "editing_tool")},
        "duplicate_of_page_id": p.duplicate_of_page_id,
    }


def field_view(f: ExtractedField) -> dict[str, Any]:
    return {
        "id": f.id, "document_id": f.document_id, "doc_type": f.doc_type, "page_id": f.page_id, "field_name": f.field_name,
        "label": FIELD_LABELS.get(f.field_name, {"id": f.field_name, "en": f.field_name}), "value": f.value, "raw_text": f.raw_text,
        "confidence": f.confidence, "bbox": f.bbox, "status": f.status, "source": f.source, "is_key_field": f.is_key_field,
        "validation": f.validation, "reviewed_at": f.reviewed_at,
    }


def check_view(c: Check) -> dict[str, Any]:
    return {"id": c.id, "category": c.category, "code": c.code, "status": c.status, "severity": c.severity, "hard": c.hard,
            "params": c.params, "evidence": c.evidence, "rule_key": c.rule_key, "rule_version": c.rule_version, "source": c.source,
            **code_text(c.code, c.params)}


def flag_view(f: Flag) -> dict[str, Any]:
    return {"id": f.id, "category": f.category, "code": f.code, "severity": f.severity, "weight": f.weight, "critical": f.critical,
            "params": f.params, "evidence": f.evidence, "status": f.status, "review_note": f.review_note, "reviewed_at": f.reviewed_at,
            **code_text(f.code, f.params)}


def finding_view(f: DamageFinding) -> dict[str, Any]:
    part = PARTS.get(f.part, {})
    dlabel = DAMAGE_TYPE_LABELS.get(f.damage_type, (f.damage_type, f.damage_type))
    return {"id": f.id, "page_id": f.page_id, "part": f.part, "part_label": {"id": part.get("label", (f.part, f.part))[0], "en": part.get("label", (f.part, f.part))[1]},
            "damage_type": f.damage_type, "damage_label": {"id": dlabel[0], "en": dlabel[1]}, "severity": f.severity, "repair_action": f.repair_action,
            "confidence": f.confidence, "bbox": f.bbox, "polygon": f.polygon, "area_ratio": f.area_ratio, "source": f.source,
            "model_version": f.model_version, "status": f.status, "note": f.note}


def recommendation_visible(db: Session, claim: Claim, principal: Principal) -> bool:
    s = get_settings()
    if not s.hide_recommendation_until_evidence_viewed:
        return True
    if principal.has(Role.SUPERVISOR, Role.COMMITTEE, Role.ADMIN, Role.SIU):
        return True
    viewed = db.scalar(select(func.count(func.distinct(AuditEvent.entity_id))).where(
        AuditEvent.claim_id == claim.id, AuditEvent.actor_user_id == principal.user_id, AuditEvent.action == "VIEW_PAGE")) or 0
    return viewed >= s.evidence_min_pages_viewed


def recommendation_view(rec: Recommendation | None, visible: bool) -> dict[str, Any] | None:
    if rec is None:
        return None
    if not visible:
        return {"hidden": True, "reason": {"id": "Buka bukti (dokumen/foto) terlebih dahulu untuk melihat rekomendasi.",
                                           "en": "Open the evidence (documents / photos) first to see the recommendation."}}
    return {
        "hidden": False, "id": rec.id, "status": rec.status, "title": RECOMMENDATION_TITLES.get(rec.status), "confidence": rec.confidence,
        "raw_confidence": rec.raw_confidence, "damage_low": rec.damage_low, "damage_high": rec.damage_high,
        "gross_low": rec.gross_low, "gross_high": rec.gross_high, "net_payable_low": rec.net_payable_low, "net_payable_high": rec.net_payable_high,
        "deductible": rec.deductible, "fraud_score": rec.fraud_score, "reasons": rec.reasons, "next_step": rec.next_step,
        "narrative": rec.narrative, "narrative_source": rec.narrative_source, "payable_breakdown": rec.payable_breakdown,
        "routing": rec.routing, "model_versions": rec.model_versions, "rule_versions": rec.rule_versions, "created_at": rec.created_at,
    }


def policy_view(p: Policy | None) -> dict[str, Any] | None:
    if p is None:
        return None
    return {"policy_number": p.policy_number, "insured_name": p.insured_name, "insured_kind": p.insured_kind, "coverage_type": p.coverage_type,
            "period_start": p.period_start, "period_end": p.period_end, "original_inception_date": p.original_inception_date,
            "sum_insured": p.sum_insured, "deductible_amount": p.deductible_amount, "extensions": p.extensions, "tpl_limit": p.tpl_limit,
            "status": p.status, "endorsements": p.endorsements, "source": p.source, "fetched_at": p.fetched_at,
            "vehicles": [{"id": v.id, "plate": v.plate, "chassis_number": v.chassis_number, "make": v.make, "model": v.model, "year": v.year,
                          "color": v.color, "category": v.category, "market_value": v.market_value} for v in p.vehicles]}


def claim_detail(db: Session, claim: Claim, principal: Principal) -> dict[str, Any]:
    files = db.scalars(select(UploadedFile).where(UploadedFile.claim_id == claim.id).order_by(UploadedFile.uploaded_at)).all()
    active_file_ids = {f.id for f in files if f.status not in ("DELETED", "SUPERSEDED")}
    pages = [p for p in db.scalars(select(Page).where(Page.claim_id == claim.id).order_by(Page.created_at, Page.page_index)) if p.file_id in active_file_ids]
    docs = db.scalars(select(Document).where(Document.claim_id == claim.id, Document.status.in_(["ACTIVE", "DUPLICATE"])).order_by(Document.created_at)).all()
    fields = db.scalars(select(ExtractedField).where(ExtractedField.document_id.in_([d.id for d in docs] or [""]))).all()
    fields_by_doc: dict[str, list[dict[str, Any]]] = {}
    for f in fields:
        fields_by_doc.setdefault(f.document_id, []).append(field_view(f))
    checks = db.scalars(select(Check).where(Check.claim_id == claim.id, Check.is_current.is_(True))).all()
    flags = db.scalars(select(Flag).where(Flag.claim_id == claim.id, Flag.is_current.is_(True))).all()
    findings = db.scalars(select(DamageFinding).where(DamageFinding.claim_id == claim.id)).all()
    rec = db.scalar(select(Recommendation).where(Recommendation.claim_id == claim.id, Recommendation.is_current.is_(True)))
    decisions = db.scalars(select(Decision).where(Decision.claim_id == claim.id).order_by(Decision.created_at)).all()
    siu = db.scalars(select(SIUCase).where(SIUCase.claim_id == claim.id).order_by(SIUCase.opened_at)).all()
    surveys = db.scalars(select(SurveyAssignment).where(SurveyAssignment.claim_id == claim.id)).all()
    messages = db.scalars(select(MessageDraft).where(MessageDraft.claim_id == claim.id).order_by(MessageDraft.created_at)).all()
    names = user_names(db, {claim.assigned_to_user_id} | {d.decided_by_user_id for d in decisions} | {d.approved_by_user_id for d in decisions}
                       | {s.surveyor_user_id for s in surveys})
    severity_order = {"FAIL": 0, "WARN": 1, "INFO": 2, "PASS": 3}
    return {
        **claim_summary(claim, names),
        "incident_time": claim.incident_time, "incident_location": claim.incident_location, "incident_lat": claim.incident_lat,
        "incident_lon": claim.incident_lon, "incident_region": claim.incident_region, "narrative": claim.narrative,
        "third_party_involved": claim.third_party_involved, "driver_name": claim.driver_name, "workshop_name": claim.workshop_name,
        "loss_kind": claim.loss_kind, "pipeline_error": claim.pipeline_error, "triaged_at": claim.triaged_at, "decided_at": claim.decided_at,
        "claimant": party_view(db.get(Party, claim.claimant_party_id) if claim.claimant_party_id else None),
        "policy": policy_view(claim.policy), "vehicle_id": claim.vehicle_id,
        "checklist": claim.checklist_status, "files": [file_view(f, principal) for f in files],
        "pages": [page_view(p, principal) for p in pages],
        "documents": [{"id": d.id, "doc_type": d.doc_type, "label": DOC_TYPES.get(d.doc_type), "file_id": d.file_id, "status": d.status,
                       "classification_confidence": d.classification_confidence, "extraction_status": d.extraction_status,
                       "page_ids": [p.id for p in pages if p.document_id == d.id], "fields": fields_by_doc.get(d.id, [])} for d in docs],
        "checks": sorted([check_view(c) for c in checks], key=lambda c: (severity_order.get(c["status"], 9), c["category"])),
        "flags": [flag_view(f) for f in flags],
        "damage_findings": [finding_view(f) for f in findings],
        "recommendation": recommendation_view(rec, recommendation_visible(db, claim, principal)),
        "decisions": [decision_view(d, names) for d in decisions],
        "siu_cases": [{"id": s.id, "status": s.status, "reason_codes": s.reason_codes, "notes": s.notes, "outcome_note": s.outcome_note,
                       "leakage_amount": s.leakage_amount, "opened_at": s.opened_at, "closed_at": s.closed_at} for s in siu],
        "surveys": [{"id": s.id, "surveyor": names.get(s.surveyor_user_id), "reason": s.reason, "status": s.status, "due_at": s.due_at,
                     "report": s.report, "completed_at": s.completed_at} for s in surveys],
        "messages": [{"id": m.id, "kind": m.kind, "subject": m.subject, "body": m.body, "source": m.source, "status": m.status,
                      "created_at": m.created_at, "sent_at": m.sent_at} for m in messages],
    }


def customer_status(db: Session, claim: Claim, principal: Principal) -> dict[str, Any]:
    files = db.scalars(select(UploadedFile).where(UploadedFile.claim_id == claim.id, UploadedFile.status.in_(["RECEIVED", "PROCESSED", "FAILED"]))
                       .order_by(UploadedFile.uploaded_at)).all()
    pages = db.scalars(select(Page).where(Page.claim_id == claim.id)).all()
    unreadable = {p.file_id for p in pages if p.needs_retake}
    retakes = []
    for f in files:
        if (f.needs_retake or f.id in unreadable) and not f.retake_dismissed:
            issues = (f.quality or {}).get("issues", [])
            for p in pages:
                if p.file_id == f.id:
                    issues = issues + [i for i in (p.quality or {}).get("issues", []) if i not in issues]
            retakes.append({"file_id": f.id, "filename": f.original_filename, "slot": f.declared_slot, "declared_type": f.declared_type,
                            "issues": quality_messages([i for i in issues if i["severity"] == "fail"], _item_label(f.declared_type, f.declared_slot))})
    sent = db.scalars(select(MessageDraft).where(MessageDraft.claim_id == claim.id, MessageDraft.status == "SENT").order_by(MessageDraft.sent_at)).all()
    status = claim.status
    steps = ["SUBMITTED", "IN_REVIEW", "DECIDED"]
    stage = 0 if status in ("DRAFT",) else 1 if status in ("SUBMITTED", "PROCESSING", "AWAITING_DOCUMENTS", "INFO_REQUESTED") else 2 if status not in (
        "APPROVED", "DECLINED", "CLOSED", "WITHDRAWN") else 3
    return {
        "id": claim.id, "claim_number": claim.claim_number, "claim_type": claim.claim_type, "status": status,
        "status_label": CLAIM_STATUS_LABELS.get(status), "stage": stage, "stages": steps, "policy_number": claim.policy_number,
        "incident_date": claim.incident_date, "incident_time": claim.incident_time, "incident_location": claim.incident_location,
        "peril": claim.peril, "narrative": claim.narrative, "third_party_involved": claim.third_party_involved,
        "driver_name": claim.driver_name, "workshop_name": claim.workshop_name, "submitted_at": claim.submitted_at,
        "processing": claim.pipeline_status in ("QUEUED", "RUNNING"),
        "checklist": claim.checklist_status, "files": [file_view(f, principal) for f in files], "retake_requests": retakes,
        "messages": [{"id": m.id, "kind": m.kind, "subject": m.subject, "body": m.body, "sent_at": m.sent_at} for m in sent],
        "approved_amount": claim.approved_amount if status in (ClaimStatus.APPROVED, ClaimStatus.CLOSED) else None,
        "can_upload": status in ("DRAFT", "SUBMITTED", "PROCESSING", "AWAITING_DOCUMENTS", "INFO_REQUESTED", "TRIAGED", "IN_REVIEW", "REFERRED_TO_SIU"),
        "can_submit": status == "DRAFT", "can_withdraw": status not in ("APPROVED", "DECLINED", "CLOSED", "WITHDRAWN", "PENDING_APPROVAL"),
        "photo_guidance": {k: {"label": v[0], "hint": v[1]} for k, v in PHOTO_SLOTS.items()},
    }
