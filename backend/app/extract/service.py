"""Run extraction for a document: rules always, LLM when the privacy gate allows, then reconcile and persist.

Fields an officer has accepted or corrected are never overwritten by a re-run.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.enums import HUMAN_FIELD_STATUSES, FieldSource, FieldStatus
from app.extract.fields import Normalized, normalize_value
from app.extract.lines import Candidate, DocText
from app.extract.rule_extractors import EXTRACTORS
from app.extract.specs import FieldSpec, spec_for
from app.llm.gateway import LLMInvalidOutput, LLMUnavailable, get_gateway
from app.llm.privacy import PrivacyGateBlocked
from app.llm.prompts import EXTRACTION_SYSTEM, extraction_model, extraction_prompt
from app.models import Claim, Document, ExtractedField, Page
from app.normalize.money import parse_idr
from app.ocr.types import union_bbox

log = logging.getLogger(__name__)
EXTRACTOR_VERSION = "rules-1.2"
KEY_FIELD_MIN_CONFIDENCE = 0.85


def document_text(db: Session, document: Document) -> DocText:
    pages = db.scalars(select(Page).where(Page.document_id == document.id).order_by(Page.file_id, Page.page_index)).all()
    return DocText([(p.id, p.ocr_lines or []) for p in pages])


def _llm_candidates(claim: Claim, doc_type: str, doc: DocText) -> tuple[dict[str, Candidate], str | None, dict[str, Any]]:
    gateway = get_gateway()
    if not gateway.enabled() or not doc.lines:
        return {}, None, {}
    try:
        result = gateway.structured("extraction", EXTRACTION_SYSTEM, extraction_prompt(doc_type, doc.lines), extraction_model(doc_type), claim.data_class)
    except PrivacyGateBlocked as exc:
        log.info("privacy gate blocked LLM extraction for %s: %s", claim.claim_number, exc)
        return {}, "PRIVACY_BLOCKED", {}
    except LLMUnavailable as exc:
        log.warning("LLM extraction unavailable: %s", exc)
        return {}, "LLM_UNAVAILABLE", {}
    except LLMInvalidOutput as exc:
        log.warning("LLM extraction invalid twice for %s: %s", claim.claim_number, exc)
        return {}, "LLM_INVALID", {}
    out: dict[str, Candidate] = {}
    for name, value in result.data:
        if name == "line_items":
            items = []
            for i, item in enumerate(value or []):
                lines = [doc.by_uid[u] for u in item.lines if u in doc.by_uid]
                total = parse_idr(item.total)
                if total is None:
                    continue
                unit = parse_idr(item.unit_price)
                qty = int(item.qty) if item.qty else (max(1, round(total / unit)) if unit else 1)
                items.append({"line": i + 1, "description": item.description, "kind": "PART", "qty": qty,
                              "unit_price": unit if unit is not None else round(total / qty), "total": total,
                              "page_id": lines[0].page_id if lines else None, "bbox": union_bbox([l.bbox for l in lines])})
            if items:
                out[name] = Candidate(items, 0.85, [], "llm")
            continue
        if value is None or value.value in (None, ""):
            continue
        lines = [doc.by_uid[u] for u in value.lines if u in doc.by_uid]
        conf = 0.9 * (sum(l.conf for l in lines) / len(lines)) if lines else 0.6  # uncited values are less trusted
        out[name] = Candidate(value.value, conf, lines, "llm")
    return out, None, {"model": result.model, "tier": result.tier, "attempts": result.attempts, "latency_ms": result.latency_ms}


def _comparable(v: Any) -> Any:
    if isinstance(v, list):
        return tuple(sorted(str(x) for x in v)) if all(not isinstance(x, dict) for x in v) else len(v)
    return v


def reconcile(spec: FieldSpec, rule: Candidate | None, llm: Candidate | None, today: date) -> tuple[Candidate | None, Normalized | None, str, float, dict]:
    rn = normalize_value(spec.kind, rule.value, today) if rule else None
    ln = normalize_value(spec.kind, llm.value, today) if llm else None
    extra: dict[str, Any] = {}
    if rule and llm and rn and ln:
        if _comparable(rn.value) == _comparable(ln.value):
            cand = rule if rule.lines else llm
            return cand, rn, FieldSource.RULES_LLM_AGREE, max(rule.conf, llm.conf, 0.95 if rn.valid else 0.7), extra
        extra["alternative"] = {"rules": rn.value, "llm": ln.value}
        if rn.valid and not ln.valid:
            return rule, rn, FieldSource.RULES, min(rule.conf, 0.7), extra
        return llm, ln, FieldSource.LLM, min(llm.conf, 0.6 if rn.valid else 0.75), extra
    if rule and rn:
        return rule, rn, FieldSource.RULES, rule.conf * (1.0 if rn.valid else 0.5), extra
    if llm and ln:
        return llm, ln, FieldSource.LLM, llm.conf * (1.0 if ln.valid else 0.5), extra
    return None, None, FieldSource.RULES, 0.0, extra


def extract_document(db: Session, claim: Claim, document: Document, today: date | None = None) -> list[ExtractedField]:
    today = today or date.today()
    specs = spec_for(document.doc_type)
    if not specs:
        document.extraction_status = "SKIPPED"
        return []
    doc = document_text(db, document)
    extractor = EXTRACTORS.get(document.doc_type)
    rule = extractor(doc) if extractor else {}
    llm, llm_error, llm_meta = _llm_candidates(claim, document.doc_type, doc)

    existing = {f.field_name: f for f in db.scalars(select(ExtractedField).where(ExtractedField.document_id == document.id))}
    results: list[ExtractedField] = []
    for spec in specs:
        current = existing.get(spec.name)
        if current is not None and current.status in HUMAN_FIELD_STATUSES:
            results.append(current)
            continue
        cand, norm, source, conf, extra = reconcile(spec, rule.get(spec.name), llm.get(spec.name), today)
        if cand is None or norm is None or norm.value in (None, "", []):
            status = FieldStatus.MISSING
            value, raw, bbox, page_id, conf = None, None, None, None, 0.0
            validation: dict[str, Any] = {"valid": False, "codes": ["NOT_FOUND"]}
        else:
            value = norm.value
            raw = cand.raw_text if cand.lines else (str(cand.value)[:500] if not isinstance(cand.value, list) else None)
            if spec.kind == "line_items" and isinstance(value, list) and value:
                page_id = value[0].get("page_id")
                bbox = union_bbox([i.get("bbox") for i in value if i.get("page_id") == page_id and i.get("bbox")])
            else:
                page_id, bbox = cand.page_id, cand.bbox
            validation = {"valid": norm.valid, "codes": norm.codes, **norm.details, **extra}
            conf = round(max(0.0, min(1.0, conf)), 4)
            low = conf < KEY_FIELD_MIN_CONFIDENCE and spec.key
            status = FieldStatus.NEEDS_REVIEW if (low or not norm.valid or "alternative" in extra) else FieldStatus.EXTRACTED
        if current is None:
            current = ExtractedField(claim_id=claim.id, document_id=document.id, doc_type=document.doc_type, field_name=spec.name)
            db.add(current)
        current.value = value
        current.raw_text = raw
        current.confidence = conf
        current.bbox = bbox
        current.page_id = page_id
        current.status = status
        current.source = source
        current.is_key_field = spec.key
        current.validation = validation
        current.extractor_version = EXTRACTOR_VERSION + (f"+{llm_meta['model']}" if llm_meta else "")
        results.append(current)
    document.extraction_status = "NEEDS_HUMAN" if llm_error == "LLM_INVALID" else "DONE"
    document.extraction_notes = {"llm": llm_meta or None, "llm_error": llm_error, "rule_fields": sorted(rule)}
    return results
