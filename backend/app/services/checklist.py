"""Missing-document detection against the claim-type checklist with live status (CL-FR-02, CL-FR-12).

Before the pipeline has classified a file, the type the customer declared (by uploading into a checklist slot)
counts provisionally as PENDING_CLASSIFICATION so the customer sees progress immediately.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.classify.classifier import viewpoint_from_slot
from app.enums import ACTIVE_FILE_STATUSES, ConfigKind
from app.i18n import DOC_TYPES, PHOTO_SLOTS
from app.models import Claim, Document, Page, UploadedFile
from app.rules.runtime import evaluate_expression
from app.services import config_store

SLOT_VIEWPOINTS = {"FRONT_LEFT", "FRONT_RIGHT", "REAR_LEFT", "REAR_RIGHT"}


def _required(item: dict[str, Any], claim: Claim) -> bool:
    expr = item.get("required_if")
    if not expr:
        return bool(item.get("required"))
    facts = {"claim": {"type": claim.claim_type, "peril": claim.peril, "third_party": bool(claim.third_party_involved),
                       "loss_kind": claim.loss_kind, "channel": claim.channel}}
    try:
        return bool(evaluate_expression(expr, facts))
    except Exception:  # noqa: BLE001 - a broken expression must not hide a document; treat as required
        return True


def evaluate_checklist(db: Session, claim: Claim) -> dict[str, Any]:
    cv = config_store.get_published(db, ConfigKind.CHECKLIST, claim.claim_type)
    content = cv.content if cv else config_store.get_content(db, ConfigKind.CHECKLIST, claim.claim_type)
    active = {s.value for s in ACTIVE_FILE_STATUSES}
    files = db.scalars(select(UploadedFile).where(UploadedFile.claim_id == claim.id, UploadedFile.status.in_(active))).all()
    files_by_id = {f.id: f for f in files}
    docs = db.scalars(select(Document).where(Document.claim_id == claim.id, Document.status == "ACTIVE")).all()
    pages = db.scalars(select(Page).where(Page.claim_id == claim.id)).all()
    pages_by_doc: dict[str, list[Page]] = {}
    for p in pages:
        if p.document_id and p.file_id in files_by_id:
            pages_by_doc.setdefault(p.document_id, []).append(p)
    classified_files = {d.file_id for d in docs}
    items_out = []
    summary = {"missing_required": 0, "missing_nonblocking": 0, "missing_optional": 0, "needs_retake": 0, "pending": 0}
    for item in content.get("items", []):
        required = _required(item, claim)
        blocking = required and (bool(item.get("blocking", True)) or bool(item.get("required_if")))
        slot = item.get("slot")
        doc_type = item["doc_type"]
        matches: list[dict[str, Any]] = []  # {"file_id", "retake": bool, "provisional": bool}
        if slot:
            want_vp = viewpoint_from_slot(slot)
            for d in docs:
                if d.doc_type != doc_type:
                    continue
                f = files_by_id.get(d.file_id)
                if f is None:
                    continue
                d_pages = pages_by_doc.get(d.id, [])
                vp_ok = slot in SLOT_VIEWPOINTS and any(p.viewpoint == slot and (p.viewpoint_source or "") != "declared" for p in d_pages)
                close_ok = slot == "DAMAGE_CLOSEUP" and any(p.viewpoint == "CLOSE_UP" for p in d_pages) and f.declared_slot in (None, "DAMAGE_CLOSEUP")
                if f.declared_slot == slot or vp_ok or close_ok or (f.declared_slot is None and want_vp and any(p.viewpoint == want_vp for p in d_pages) and slot in SLOT_VIEWPOINTS):
                    matches.append({"file_id": f.id, "retake": f.needs_retake and not f.retake_dismissed, "provisional": False})
            for f in files:
                if f.id not in classified_files and f.declared_slot == slot:
                    matches.append({"file_id": f.id, "retake": f.needs_retake and not f.retake_dismissed, "provisional": True})
        else:
            for d in docs:
                if d.doc_type == doc_type and d.file_id in files_by_id:
                    f = files_by_id[d.file_id]
                    retake = any(p.needs_retake for p in pages_by_doc.get(d.id, [])) and not f.retake_dismissed
                    matches.append({"file_id": f.id, "retake": retake, "provisional": False})
            for f in files:
                if f.id not in classified_files and f.declared_type == doc_type:
                    matches.append({"file_id": f.id, "retake": f.needs_retake and not f.retake_dismissed, "provisional": True})
        unique: dict[str, dict[str, Any]] = {}
        for m in matches:
            prev = unique.get(m["file_id"])
            unique[m["file_id"]] = m if prev is None else {**prev, "retake": prev["retake"] and m["retake"]}
        good = [m for m in unique.values() if not m["retake"]]
        min_count = int(item.get("min_count") or 1)
        if doc_type == "POLICY_SCHEDULE" and not good and claim.policy_id:
            status = "SATISFIED_BY_SYSTEM"
        elif len([m for m in good if not m["provisional"]]) >= min_count:
            status = "SATISFIED"
        elif len(good) >= min_count:
            status = "PENDING_CLASSIFICATION"
            summary["pending"] += 1
        elif unique:
            status = "NEEDS_RETAKE"
            summary["needs_retake"] += 1
        else:
            status = "MISSING"
            if blocking:
                summary["missing_required"] += 1
            elif required:
                summary["missing_nonblocking"] += 1
            else:
                summary["missing_optional"] += 1
        if slot:
            label, hint = PHOTO_SLOTS[slot]
        else:
            label, hint = DOC_TYPES.get(doc_type, {"id": doc_type, "en": doc_type}), None
        items_out.append({
            "key": item["key"], "doc_type": doc_type, "slot": slot, "required": required, "blocking": blocking,
            "min_count": min_count, "status": status, "count": len(good), "file_ids": sorted(unique),
            "label": label, "hint": hint,
        })
    summary["complete"] = summary["missing_required"] == 0 and summary["needs_retake"] == 0
    return {"claim_type": claim.claim_type, "version": cv.version if cv else 0, "items": items_out, "summary": summary}


def missing_items(checklist: dict[str, Any], include_nonblocking: bool = True) -> list[dict[str, Any]]:
    return [i for i in checklist["items"] if i["status"] in ("MISSING",) and i["required"] and (i["blocking"] or include_nonblocking)]


def retake_items(checklist: dict[str, Any]) -> list[dict[str, Any]]:
    return [i for i in checklist["items"] if i["status"] == "NEEDS_RETAKE"]
