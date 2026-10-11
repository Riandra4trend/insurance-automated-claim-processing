"""Assessment step: facts -> GoRules decision tables -> checks, flags, fraud score, payable, recommendation, routing.

Python gathers raw facts (with the evidence behind each one); every threshold and outcome lives in the
versioned decision tables. Model and rule versions are stored with the recommendation for reproducibility.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, update

from app.damage.consistency import dominant_photo_color, narrative_match, photographed_zones, same_vehicle, unverified_estimate_lines
from app.damage.costing import estimate_costs
from app.damage.taxonomy import part_label
from app.enums import (
    PHOTO_DOC_TYPES,
    CheckCategory,
    CheckStatus,
    ClaimStatus,
    ClaimType,
    FlagCategory,
    FlagStatus,
    LossKind,
    Peril,
    PipelineStatus,
    RecommendationStatus,
    Severity,
)
from app.extract.doc_checks import document_checks
from app.extract.specs import key_fields
from app.llm.gateway import LLMInvalidOutput, LLMUnavailable, get_gateway
from app.llm.privacy import PrivacyGateBlocked
from app.llm.prompts import CONTRADICTION_SYSTEM, ContradictionOut, contradiction_prompt
from app.models import Check, DamageFinding, Document, ExtractedField, Flag, Page, Party, Recommendation, SurveyAssignment
from app.normalize.names import is_company, name_similarity
from app.normalize.plates import plates_match, plates_similar
from app.normalize.text import location_similarity, working_days_between
from app.normalize.vehicle import canonical_color, chassis_match, colors_compatible, vehicle_category
from app.ocr.engines import ocr_versions
from app.pipeline.context import Ctx
from app.rules.runtime import get_rules
from app.services import fraud as fraud_svc
from app.services import recommendation as rec_svc
from app.services.claim_state import set_status
from app.services.fraud_model import get_fraud_model
from app.services.graph import claim_graph
from app.services.payable import compute_payable
from app.services.routing import apply_routing
from app.vision.embedding import get_embedder

log = logging.getLogger(__name__)
PHOTO_TYPES = {t.value for t in PHOTO_DOC_TYPES}
CHECK_RULE_KEYS = ("coverage", "consistency")
FLAG_RULE_KEYS = ("integrity", "red_flags")


def _date(v: Any) -> date | None:
    if v in (None, "", "LIFETIME"):
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _ev_field(f: ExtractedField | None) -> list[dict[str, Any]]:
    if f is None:
        return []
    return [{"document_id": f.document_id, "doc_type": f.doc_type, "field_id": f.id, "field": f.field_name, "page_id": f.page_id, "bbox": f.bbox}]


class Evidence:
    """Fields, documents and parameters per fact, attached to the checks the rules produce."""

    def __init__(self) -> None:
        self.by_code: dict[str, dict[str, Any]] = {}

    def add(self, codes: list[str], params: dict[str, Any] | None = None, evidence: list[dict[str, Any]] | None = None) -> None:
        for code in codes:
            entry = self.by_code.setdefault(code, {"params": {}, "evidence": []})
            entry["params"].update(params or {})
            entry["evidence"].extend(evidence or [])

    def get(self, code: str) -> dict[str, Any]:
        return self.by_code.get(code, {"params": {}, "evidence": []})


def _best_fields(docs: list[Document], fields_by_doc: dict[str, list[ExtractedField]], doc_type: str) -> dict[str, ExtractedField]:
    candidates = [d for d in docs if d.doc_type == doc_type]
    if not candidates:
        return {}

    def score(d: Document):
        fs = fields_by_doc.get(d.id, [])
        return (sum(1 for f in fs if f.value not in (None, "", [])), sum(1 for f in fs if f.status in ("ACCEPTED", "CORRECTED")),
                d.classification_confidence, d.created_at)

    best = max(candidates, key=score)
    return {f.field_name: f for f in fields_by_doc.get(best.id, [])}


def _v(fields: dict[str, ExtractedField], name: str) -> Any:
    f = fields.get(name)
    return f.value if f is not None and f.status != "MISSING" else None


def match_vehicle(policy: Any, stnk: dict[str, ExtractedField]) -> tuple[Any, list[Any], list[tuple[Any, str | None]]]:
    """Insured vehicle matching the STNK: chassis (exact, then one-character OCR slip) before plate."""
    stnk_plate, stnk_chassis = _v(stnk, "plate"), _v(stnk, "chassis_number")
    vehicles = list(policy.vehicles) if policy else []
    plate_hits = [v for v in vehicles if plates_match(stnk_plate, v.plate)]
    chassis_results = [(v, chassis_match(stnk_chassis, v.chassis_number)) for v in vehicles]
    chassis_hit = next((v for v, r in chassis_results if r == "MATCH"), None) or next((v for v, r in chassis_results if r == "NEAR"), None)
    return chassis_hit or (plate_hits[0] if plate_hits else None), plate_hits, chassis_results


def build_facts(ctx: Ctx, docs: list[Document], fields_by_doc: dict[str, list[ExtractedField]], pages: list[Page],
                files: dict[str, Any], damage: dict[str, Any], checks_so_far: list[dict[str, Any]]) -> tuple[dict[str, Any], Evidence, dict[str, Any]]:
    claim, db, biz = ctx.claim, ctx.db, ctx.business
    policy = claim.policy
    ev = Evidence()
    ktp, sim, stnk = (_best_fields(docs, fields_by_doc, t) for t in ("KTP", "SIM", "STNK"))
    form, police = _best_fields(docs, fields_by_doc, "CLAIM_FORM"), _best_fields(docs, fields_by_doc, "POLICE_REPORT")
    est, inv, bank = (_best_fields(docs, fields_by_doc, t) for t in ("REPAIR_ESTIMATE", "INVOICE", "BANK_BOOK"))
    pol_doc = _best_fields(docs, fields_by_doc, "POLICY_SCHEDULE")
    party = db.get(Party, claim.claimant_party_id) if claim.claimant_party_id else None
    incident = claim.incident_date or _date(_v(form, "incident_date"))

    # ---- vehicle on policy ---------------------------------------------------------------------
    stnk_plate, stnk_chassis = _v(stnk, "plate"), _v(stnk, "chassis_number")
    vehicles = list(policy.vehicles) if policy else []
    matched, plate_hits, chassis_results = match_vehicle(policy, stnk)
    chassis_hit = matched if matched is not None and any(v is matched and r in ("MATCH", "NEAR") for v, r in chassis_results) else None
    on_policy = True if matched else (False if (stnk_plate or stnk_chassis) and vehicles else None)
    plate_stnk_policy = "MATCH" if plate_hits else ("MISMATCH" if stnk_plate and any(v.plate for v in vehicles) else None)
    ch_vals = [r for _, r in chassis_results if r]
    chassis_stnk_policy = "MATCH" if "MATCH" in ch_vals else ("NEAR" if "NEAR" in ch_vals else ("MISMATCH" if ch_vals else None))
    if matched is not None:
        claim.vehicle_id = matched.id
    pol_plate = matched.plate if matched else (vehicles[0].plate if len(vehicles) == 1 else None)
    pol_chassis = matched.chassis_number if matched else (vehicles[0].chassis_number if len(vehicles) == 1 else None)
    ev.add(["PLATE_MATCH_STNK_POLICY", "PLATE_MISMATCH_STNK_POLICY"], {"a": stnk_plate, "b": pol_plate}, _ev_field(stnk.get("plate")))
    ev.add(["CHASSIS_MATCH_STNK_POLICY", "CHASSIS_MISMATCH_STNK_POLICY", "CHASSIS_NEAR_STNK_POLICY"], {"a": stnk_chassis, "b": pol_chassis}, _ev_field(stnk.get("chassis_number")))
    ev.add(["COV_VEHICLE_ON_POLICY", "COV_VEHICLE_NOT_ON_POLICY"], {"basis": "chassis" if chassis_hit else "plate"},
           _ev_field(stnk.get("chassis_number")) + _ev_field(stnk.get("plate")))

    make = (matched.make if matched else None) or (_v(stnk, "make") or None)
    model = (matched.model if matched else None) or (_v(stnk, "model") or None)
    year = (matched.year if matched else None) or _v(stnk, "year")
    category = vehicle_category(_v(stnk, "vehicle_kind"), _v(stnk, "model")) if stnk else (matched.category if matched else "CAR")
    cc = _v(stnk, "cc") or (matched.cc if matched else None)
    vehicle_value = (matched.market_value if matched and matched.market_value else None) or (policy.sum_insured if policy else None)

    # ---- loss kind / total loss --------------------------------------------------------------
    loss_kind = LossKind.TOTAL if claim.claim_type == ClaimType.MOTOR_TL else LossKind.PARTIAL
    share = None
    if damage.get("high") and vehicle_value:
        share = round(damage["high"] / vehicle_value, 3)
        if ctx.settings.p1_features and claim.claim_type == ClaimType.MOTOR_OD and share >= float(biz.get("total_loss_threshold", 0.75)):
            loss_kind = LossKind.TOTAL
    claim.loss_kind = loss_kind

    # ---- SIM ------------------------------------------------------------------------------------
    sim_expiry = _date(_v(sim, "expiry_date"))
    days_valid = (sim_expiry - incident).days if sim_expiry and incident else None
    ev.add(["COV_SIM_EXPIRED", "COV_SIM_VALID"], {"expiry": sim_expiry.isoformat() if sim_expiry else None}, _ev_field(sim.get("expiry_date")))
    ev.add(["COV_SIM_WRONG_CLASS"], {"sim_class": _v(sim, "sim_class"), "category": category}, _ev_field(sim.get("sim_class")))
    sim_class_ok, _ = get_rules().first(db, "sim_class", {"vehicle": {"category": category, "cc": cc}, "sim": {"class": _v(sim, "sim_class")}})

    # ---- policy timing --------------------------------------------------------------------------
    days_from_start = days_to_end = since_inception = since_si = None
    is_renewal = False
    if policy and incident:
        days_from_start = (incident - policy.period_start).days
        days_to_end = (policy.period_end - incident).days
        inception = policy.original_inception_date or policy.period_start
        is_renewal = policy.original_inception_date is not None and policy.original_inception_date < policy.period_start
        since_inception = (incident - inception).days
        increases = [_date(e.get("date")) for e in (policy.endorsements or []) if (e.get("type") or "").upper() == "SI_INCREASE"]
        increases = [d for d in increases if d and d <= incident]
        if increases:
            since_si = (incident - max(increases)).days
        ev.add(["COV_OUTSIDE_PERIOD"], {"incident_date": incident.isoformat(), "start": policy.period_start.isoformat(), "end": policy.period_end.isoformat()})
        ev.add(["RF_EARLY_CLAIM_INCEPTION"], {"days": since_inception})
        ev.add(["RF_EARLY_CLAIM_SI_INCREASE"], {"days": since_si})
        ev.add(["RF_NEAR_EXPIRY"], {"days": days_to_end})
        ev.add(["COV_POLICY_INACTIVE"], {"status": policy.status})
    ev.add(["COV_POLICY_NOT_FOUND"], {"policy_number": claim.policy_number})
    ev.add(["COV_EXTENSION_MISSING", "COV_PERIL_COVERED"], {"peril": claim.peril})

    # ---- notification ---------------------------------------------------------------------------
    tz = ZoneInfo(ctx.settings.timezone)
    reported = (claim.submitted_at or claim.created_at).astimezone(tz).date()
    holidays = {_date(h) for h in biz.get("holidays", [])} - {None}
    cal_days = (reported - incident).days if incident else None
    work_days = working_days_between(incident, reported, holidays) if incident else None
    deadline = (policy.notification_deadline_days if policy and policy.notification_deadline_days else None) or int(biz.get("notification_deadline_working_days", 5))
    ev.add(["COV_LATE_NOTIFICATION"], {"working_days": work_days, "deadline": deadline})
    ev.add(["RF_LATE_REPORTING"], {"days": cal_days})

    # ---- names ----------------------------------------------------------------------------------
    insured = policy.insured_name if policy else _v(pol_doc, "insured_name")
    ktp_name = _v(ktp, "name")
    s_ktp_policy = name_similarity(ktp_name, insured)
    driver = claim.driver_name or _v(form, "driver_name") or (party.name if party else None)
    s_sim_driver = name_similarity(_v(sim, "name"), driver)
    holder = _v(bank, "account_holder") or (party.bank_account_holder if party else None)
    s_bank = name_similarity(holder, party.name if party else ktp_name) if holder else None
    ev.add(["NAME_MISMATCH_KTP_POLICY", "NAME_PARTIAL_KTP_POLICY", "NAME_MATCH_KTP_POLICY"], {"a": ktp_name, "b": insured, "score": s_ktp_policy}, _ev_field(ktp.get("name")))
    ev.add(["NAME_MISMATCH_SIM_DRIVER", "NAME_MATCH_SIM_DRIVER"], {"a": _v(sim, "name"), "b": driver}, _ev_field(sim.get("name")))
    ev.add(["BANK_HOLDER_MISMATCH"], {"a": holder, "b": party.name if party else None}, _ev_field(bank.get("account_holder")))

    # ---- photos: plate, chassis, colour, same vehicle ------------------------------------------
    photo_pages = [p for p in pages if p.page_class in PHOTO_TYPES]
    plate_reads = [(p, p.plate_text, p.plate_confidence or 0) for p in photo_pages if p.plate_text]
    plate_photo = None
    if stnk_plate and plate_reads:
        if any(plates_similar(t, stnk_plate) for _, t, _c in plate_reads):
            plate_photo = "MATCH"
        elif any(c >= 0.8 for _, _t, c in plate_reads):
            plate_photo = "MISMATCH"  # confident reads, all at least two characters away from the STNK
    photo_ev = [{"page_id": p.id, "doc_type": p.page_class, "bbox": None} for p, _t, _c in plate_reads[:3]]
    ev.add(["PLATE_MATCH_PHOTO_STNK", "PLATE_MISMATCH_PHOTO_STNK"], {"a": plate_reads[0][1] if plate_reads else None, "b": stnk_plate}, photo_ev + _ev_field(stnk.get("plate")))
    chassis_reads = [(p, p.chassis_text) for p in photo_pages if p.chassis_text]
    chassis_photo = None
    if stnk_chassis and chassis_reads:
        results = [chassis_match(t, stnk_chassis) for _, t in chassis_reads]
        chassis_photo = "MATCH" if "MATCH" in results else ("NEAR" if "NEAR" in results else "MISMATCH")
        ev.add(["CHASSIS_MATCH_PHOTO_STNK", "CHASSIS_MISMATCH_PHOTO_STNK", "CHASSIS_NEAR_PHOTO_STNK"], {"a": chassis_reads[0][1], "b": stnk_chassis},
               [{"page_id": chassis_reads[0][0].id}] + _ev_field(stnk.get("chassis_number")))
    photo_facts = [{"plate": p.plate_text if (p.plate_confidence or 0) >= 0.6 else None, "color": p.dominant_color,
                    "slot": files[p.file_id].declared_slot, "page_id": p.id} for p in photo_pages if p.page_class == "DAMAGE_PHOTO"]
    same, same_detail = same_vehicle(photo_facts)
    photo_color = dominant_photo_color(photo_facts)
    stnk_color = canonical_color(_v(stnk, "color"))
    color_ok = colors_compatible(photo_color, stnk_color) if photo_color and stnk_color else None
    ev.add(["VEHICLE_INCONSISTENT_ACROSS_PHOTOS"], {"detail": same_detail}, [{"page_id": p["page_id"]} for p in photo_facts[:4]])
    ev.add(["COLOR_MISMATCH_PHOTO_STNK"], {"a": photo_color, "b": _v(stnk, "color")}, _ev_field(stnk.get("color")))

    # ---- dates, amounts, location ----------------------------------------------------------------
    form_date, police_date = _date(_v(form, "incident_date")), _date(_v(police, "incident_date"))
    fp_diff = abs((form_date - police_date).days) if form_date and police_date else None
    fc_diff = abs((form_date - claim.incident_date).days) if form_date and claim.incident_date else None
    ev.add(["DATE_MISMATCH_FORM_POLICE"], {"days": fp_diff}, _ev_field(form.get("incident_date")) + _ev_field(police.get("incident_date")))
    ev.add(["DATE_MISMATCH_FORM_CLAIM"], {"days": fc_diff}, _ev_field(form.get("incident_date")))
    est_total, inv_total = _v(est, "total"), _v(inv, "total")
    ratio = round(inv_total / est_total, 3) if isinstance(est_total, int) and isinstance(inv_total, int) and est_total > 0 else None
    ev.add(["INVOICE_EXCEEDS_ESTIMATE"], {"invoice": inv_total, "estimate": est_total, "ratio": ratio}, _ev_field(inv.get("total")) + _ev_field(est.get("total")))
    loc_sim = location_similarity(_v(form, "location") or claim.incident_location, _v(police, "location"))
    ev.add(["LOCATION_MISMATCH_FORM_POLICE"], {"score": loc_sim}, _ev_field(form.get("location")) + _ev_field(police.get("location")))
    workshop_total = inv_total if isinstance(inv_total, int) else (est_total if isinstance(est_total, int) else None)
    tpl_over = None
    if claim.claim_type == ClaimType.MOTOR_TPL and policy and policy.tpl_limit and workshop_total:
        tpl_over = workshop_total > policy.tpl_limit
        ev.add(["COV_TPL_LIMIT_EXCEEDED"], {"amount": workshop_total, "limit": policy.tpl_limit})

    # ---- integrity (from the integrity step) ------------------------------------------------------
    integ = ctx.state.get("integrity") or {}
    before, after = [], []
    for ph in integ.get("photos", []):
        taken = ph.get("taken")
        if taken and incident:
            d = datetime.fromisoformat(taken).date()
            (before if d < incident else after).append(((incident - d).days if d < incident else (d - incident).days, ph["page_id"]))
    gps = [(ph["gps_km"], ph["page_id"]) for ph in integ.get("photos", []) if ph.get("gps_km") is not None]
    if before:
        ev.add(["META_PHOTO_PREDATES_INCIDENT"], {"days": max(before)[0]}, [{"page_id": max(before)[1]}])
    if after:
        ev.add(["META_PHOTO_LONG_AFTER_INCIDENT"], {"days": max(after)[0]}, [{"page_id": max(after)[1]}])
    if gps:
        ev.add(["META_GPS_FAR_FROM_INCIDENT"], {"km": max(gps)[0]}, [{"page_id": max(gps)[1]}])
    edited = integ.get("edited", [])
    if edited:
        ev.add(["META_EDITING_SOFTWARE"], {"tool": edited[0].get("tool")}, [{"page_id": e["page_id"]} for e in edited])
    reused = integ.get("reused_photos", [])
    if reused:
        best = min(reused, key=lambda r: r["distance"])
        ev.add(["PHOTO_REUSED_OTHER_CLAIM"], {"other_claim": best["other_claim"], "distance": best["distance"]},
               [{"page_id": r["page_id"], "other_claim": r["other_claim"]} for r in reused])
    reused_docs = integ.get("reused_docs", [])
    if reused_docs:
        ev.add(["DOC_REUSED_OTHER_CLAIM"], {"doc_type": reused_docs[0]["doc_type"], "other_claim": reused_docs[0]["other_claim"]},
               [{"document_id": r["document_id"], "doc_type": r["doc_type"]} for r in reused_docs])

    # ---- history, shared contacts, anomaly, links --------------------------------------------------
    from app.core_system.client import HistoryItem

    history = [HistoryItem(claim_number=h["claim_number"], incident_date=_date(h.get("incident_date")), status=h.get("status"))
               for h in (ctx.state.get("policy") or {}).get("history", [])]
    n12, prior = fraud_svc.claims_last_12m(db, claim, incident, matched.chassis_number if matched else None, history)
    ev.add(["RF_FREQUENT_CLAIMS"], {"count": n12, "claims": prior})
    shared = fraud_svc.shared_contacts(db, claim)
    ev.add(["RF_SHARED_BANK_ACCOUNT"], {"count": shared["bank_unrelated"], "claims": shared["bank_claims"]})
    ev.add(["RF_SHARED_PHONE"], {"count": shared["phone_unrelated"], "claims": shared["phone_claims"]})
    anomaly = fraud_svc.peer_anomaly(db, claim, make, model, damage.get("high") or workshop_total) if ctx.settings.p1_features else None
    if anomaly:
        claim.anomaly_score = anomaly["score"]
        ev.add(["ANOMALY_AMOUNT_VS_PEERS"], {"peer_group": anomaly["peer_group"], "score": anomaly["score"]})
    links = claim_graph(db, claim, hops=1) if ctx.settings.p1_features else {"linked_claims": 0, "linked_claim_numbers": []}
    ev.add(["LINK_RING_SUSPECTED"], {"count": links["linked_claims"], "claims": links["linked_claim_numbers"]})

    # ---- extraction summary -------------------------------------------------------------------
    key_values: list[float] = []
    for doc in docs:
        keys = key_fields(doc.doc_type)
        for f in fields_by_doc.get(doc.id, []):
            if f.field_name in keys and f.status != "MISSING" and f.value not in (None, "", []):
                key_values.append(1.0 if f.status in ("ACCEPTED", "CORRECTED") else f.confidence)
    missing_key = sum(1 for c in checks_so_far if c["code"] == "FIELD_MISSING")
    nik_f = ktp.get("nik")
    nik_invalid = bool(nik_f and nik_f.value and not (nik_f.validation or {}).get("valid", True))
    if nik_invalid:
        ev.add(["RF_INVALID_NIK"], {}, _ev_field(nik_f))

    checklist = claim.checklist_status or {}
    summary = checklist.get("summary", {})
    facts: dict[str, Any] = {
        "claim": {"type": claim.claim_type, "peril": claim.peril, "loss_kind": loss_kind, "third_party": bool(claim.third_party_involved), "channel": claim.channel},
        "policy": {"found": policy is not None, "status": policy.status if policy else None,
                   "coverage_type": policy.coverage_type if policy else None, "extensions": list(policy.extensions or []) if policy else [],
                   "days_from_start": days_from_start, "days_to_end": days_to_end, "days_since_inception": since_inception,
                   "is_renewal": is_renewal, "days_since_si_increase": since_si, "sum_insured": policy.sum_insured if policy else None,
                   "tpl_limit": policy.tpl_limit if policy else None},
        "vehicle": {"on_policy": on_policy, "category": category, "cc": cc, "make": make, "model": model, "year": year, "value": vehicle_value},
        "sim": {"applicable": claim.peril != Peril.THEFT, "present": bool(sim), "class": _v(sim, "sim_class"),
                "days_valid_after_incident": days_valid, "class_ok": sim_class_ok.get("class_ok")},
        "notification": {"calendar_days": cal_days, "working_days": work_days, "deadline_days": deadline,
                         "days_over_deadline": (work_days - deadline) if work_days is not None else None},
        "names": {"ktp_policy": s_ktp_policy, "insured_is_company": is_company(insured), "sim_driver": s_sim_driver, "bank_holder_claimant": s_bank},
        "vehicle_ids": {"plate_stnk_policy": plate_stnk_policy, "chassis_stnk_policy": chassis_stnk_policy,
                        "plate_photo_stnk": plate_photo, "chassis_photo_stnk": chassis_photo},
        "dates": {"form_police_diff_days": fp_diff, "form_claim_diff_days": fc_diff},
        "amounts": {"invoice_estimate_ratio": ratio, "estimate_total": est_total, "invoice_total": inv_total, "tpl_over_limit": tpl_over},
        "location": {"form_police_similarity": loc_sim},
        "photos": {"same_vehicle": same, "color_matches_stnk": color_ok, "count": len(photo_pages)},
        "integrity": {"photo_days_before_incident": max(before)[0] if before else None, "photo_days_after_incident": max(after)[0] if after else None,
                      "gps_max_km": max(gps)[0] if gps else None, "editing_software_count": len(edited), "reused_photo_count": len(reused),
                      "duplicate_claim_docs_other_claims": len(reused_docs), "missing_metadata": integ.get("missing_meta", 0)},
        "history": {"claims_12m": n12},
        "shared": {"bank_unrelated": shared["bank_unrelated"], "phone_unrelated": shared["phone_unrelated"]},
        "anomaly": {"score": anomaly["score"] if anomaly else None},
        "links": {"linked_claims": links["linked_claims"]},
        "extraction": {"missing_key_fields": missing_key, "min_key_confidence": round(min(key_values), 4) if key_values else None, "nik_invalid": nik_invalid},
        "damage": {"applicable": claim.peril != Peril.THEFT, "model_available": damage.get("model_available", False), "confidence": damage.get("confidence"),
                   "low": damage.get("low"), "high": damage.get("high"), "share_of_value": share, "findings": damage.get("findings", 0)},
        "completeness": {"missing_required": summary.get("missing_required", 0), "needs_retake": summary.get("needs_retake", 0),
                         "missing_nonblocking": summary.get("missing_nonblocking", 0)},
    }
    model = get_fraud_model() if ctx.settings.p1_features else None
    if model is not None:
        try:
            scored = model.score(facts)
            facts["model"] = {"fraud_probability": scored["probability"], "version": scored["version"]}
            ev.add(["MODEL_FRAUD_SCORE_HIGH"], {"score": scored["probability"], "top_features": scored["top_features"]})
        except Exception as exc:  # noqa: BLE001 - a broken model must not stop triage
            log.warning("fraud model scoring failed: %s", exc)
    facts.setdefault("model", {"fraud_probability": None})
    extra = {"workshop_total": workshop_total, "vehicle_value": vehicle_value, "make": make, "model": model, "year": year,
             "stnk_fields": stnk, "form_fields": form, "est_fields": est, "inv_fields": inv, "sim_fields": sim, "ktp_fields": ktp}
    return facts, ev, extra


# ------------------------------------------------------------------------------------------------ damage summary
def damage_summary(ctx: Ctx, pages: list[Page], files: dict[str, Any], est_items: list[dict[str, Any]], est_doc_type: str | None,
                   make: str | None, model: str | None, year: int | None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    claim, db, biz = ctx.claim, ctx.db, ctx.business
    checks: list[dict[str, Any]] = []
    findings = db.scalars(select(DamageFinding).where(DamageFinding.claim_id == claim.id, DamageFinding.status == "ACTIVE")).all()
    photo_pages = [p for p in pages if p.page_class in PHOTO_TYPES]
    model_info = ctx.state.get("damage_model")
    theft = claim.peril == Peril.THEFT
    summary: dict[str, Any] = {"model_available": bool(model_info), "findings": len(findings)}
    if findings:
        cost = estimate_costs(db, findings, make, model, year, claim.incident_region, claim.id)
        summary.update(low=cost.low, high=cost.high, confidence=cost.confidence, cost=cost.to_dict())
        for gap in cost.gaps:
            checks.append({"category": CheckCategory.DAMAGE, "code": "PRICE_LIST_GAP", "status": CheckStatus.INFO, "severity": Severity.LOW,
                           "params": {"part": {"id": part_label(gap, "id"), "en": part_label(gap, "en")}, "vehicle": cost.vehicle}, "evidence": []})
        human = [f for f in findings if f.source in ("OFFICER", "SURVEYOR")]
        if human:  # an officer or surveyor has assessed the damage: high confidence
            summary["confidence"] = max(summary["confidence"], 0.9)
        if summary["confidence"] < float(biz.get("surveyor_confidence_threshold", 0.6)):
            checks.append({"category": CheckCategory.DAMAGE, "code": "DAMAGE_LOW_CONFIDENCE", "status": CheckStatus.WARN, "severity": Severity.MEDIUM,
                           "params": {"confidence": summary["confidence"]}, "evidence": [{"page_id": f.page_id} for f in findings[:3]]})
    elif not theft and photo_pages:
        if not model_info:
            checks.append({"category": CheckCategory.DAMAGE, "code": "DAMAGE_MODEL_UNAVAILABLE", "status": CheckStatus.WARN, "severity": Severity.MEDIUM, "params": {}, "evidence": []})
        else:
            checks.append({"category": CheckCategory.DAMAGE, "code": "DAMAGE_NONE_DETECTED", "status": CheckStatus.WARN, "severity": Severity.MEDIUM,
                           "params": {}, "evidence": [{"page_id": p.id} for p in photo_pages[:3]]})
    no_vehicle = [p for p in photo_pages if p.vehicle_detected is False and files[p.file_id].declared_slot not in ("ODOMETER", "CHASSIS", "PLATE", "SCENE")]
    if no_vehicle:
        checks.append({"category": CheckCategory.DAMAGE, "code": "DAMAGE_NO_VEHICLE_DETECTED", "status": CheckStatus.WARN, "severity": Severity.LOW,
                       "params": {"count": len(no_vehicle)}, "evidence": [{"page_id": p.id} for p in no_vehicle]})
    if theft:
        summary["confidence"] = 1.0  # not applicable

    damaged_parts = sorted({f.part for f in findings})
    if ctx.settings.p1_features and findings:
        match, expected, observed = narrative_match(claim.narrative, damaged_parts)
        if match is False:
            checks.append({"category": CheckCategory.DAMAGE, "code": "NARRATIVE_DAMAGE_MISMATCH", "status": CheckStatus.WARN, "severity": Severity.MEDIUM,
                           "params": {"expected": sorted(expected or []), "observed": sorted(observed)}, "evidence": [{"page_id": f.page_id} for f in findings[:3]]})
        elif match is True:
            checks.append({"category": CheckCategory.DAMAGE, "code": "NARRATIVE_DAMAGE_CONSISTENT", "status": CheckStatus.PASS, "severity": Severity.LOW,
                           "params": {}, "evidence": [{"page_id": f.page_id} for f in findings[:2]]})
        summary["narrative_match"] = match
        if est_items:
            zones = photographed_zones([p.viewpoint for p in photo_pages])
            unverified = unverified_estimate_lines(est_items, set(damaged_parts), zones)
            summary["unverified_estimate_lines"] = len(unverified)
            if unverified:
                checks.append({"category": CheckCategory.DAMAGE, "code": "ESTIMATE_LINES_NOT_VISIBLE", "status": CheckStatus.WARN, "severity": Severity.MEDIUM,
                               "params": {"doc_type": est_doc_type, "lines": [u["line"] for u in unverified],
                                          "parts": [{"id": part_label(u["part"], "id"), "en": part_label(u["part"], "en")} for u in unverified]},
                               "evidence": [{"page_id": u["page_id"], "bbox": u["bbox"], "doc_type": est_doc_type, "line": u["line"]} for u in unverified]})
    return summary, checks


# ------------------------------------------------------------------------------------------------ persistence
def _signature(code: str, params: dict[str, Any]) -> str:
    return hashlib.sha1((code + json.dumps(params or {}, sort_keys=True, default=str)).encode()).hexdigest()


def persist_checks(ctx: Ctx, checks: list[dict[str, Any]]) -> None:
    db, claim = ctx.db, ctx.claim
    db.execute(update(Check).where(Check.claim_id == claim.id, Check.is_current.is_(True)).values(is_current=False))
    seen: set[tuple[str, str]] = set()
    for c in checks:
        key = (c["code"], json.dumps(c.get("params") or {}, sort_keys=True, default=str))
        if key in seen:
            continue
        seen.add(key)
        db.add(Check(claim_id=claim.id, run_id=ctx.run.id, category=c["category"], code=c["code"], status=c["status"],
                     severity=c.get("severity", "LOW"), hard=bool(c.get("hard")), params=c.get("params") or {},
                     evidence=c.get("evidence") or [], rule_key=c.get("rule_key"), rule_version=c.get("rule_version"),
                     source=c.get("source", "PIPELINE"), is_current=True))


def persist_flags(ctx: Ctx, flags: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Replace current flags but keep the review outcome (dismissed / confirmed) of identical earlier flags."""
    db, claim = ctx.db, ctx.claim
    # The latest human review of a signal wins, whichever run's row it was recorded on (a reviewer may act on a
    # row that a concurrent run has just superseded; the review also queues a new run that picks it up here).
    by_sig: dict[str, Flag] = {}
    by_code: dict[str, Flag] = {}
    reviewed = db.scalars(select(Flag).where(Flag.claim_id == claim.id, Flag.reviewed_at.is_not(None)).order_by(Flag.reviewed_at.desc()))
    for row in reviewed:
        by_sig.setdefault(row.signature, row)
        by_code.setdefault(row.code, row)
    db.execute(update(Flag).where(Flag.claim_id == claim.id, Flag.is_current.is_(True)).values(is_current=False))
    out = []
    for f in flags:
        sig = _signature(f["code"], f.get("params") or {})
        prev = by_sig.get(sig) or by_code.get(f["code"])
        status = prev.status if prev is not None else FlagStatus.OPEN
        row = Flag(claim_id=claim.id, run_id=ctx.run.id, category=f["category"], code=f["code"], severity=f["severity"],
                   weight=float(f.get("weight") or 0), critical=bool(f.get("critical")), params=f.get("params") or {},
                   evidence=f.get("evidence") or [], signature=sig, status=status, is_current=True,
                   reviewed_by_user_id=prev.reviewed_by_user_id if prev else None, reviewed_at=prev.reviewed_at if prev else None,
                   review_note=prev.review_note if prev else None)
        db.add(row)
        out.append({**f, "status": status})
    return out


# ------------------------------------------------------------------------------------------------ the step
def _contradictions(ctx: Ctx, facts: dict[str, Any], extra: dict[str, Any]) -> list[dict[str, Any]]:
    gateway = get_gateway()
    if not (ctx.settings.p1_features and gateway.enabled()):
        return []
    def vals(fields: dict[str, ExtractedField]) -> dict[str, Any]:
        return {k: f.value for k, f in fields.items() if f.value not in (None, "", []) and k not in ("line_items",)}
    payload = {"claim": {"type": ctx.claim.claim_type, "peril": ctx.claim.peril, "incident_date": ctx.claim.incident_date,
                         "incident_time": ctx.claim.incident_time, "location": ctx.claim.incident_location, "narrative": ctx.claim.narrative},
               "claim_form": vals(extra["form_fields"]), "stnk": vals(extra["stnk_fields"]), "repair_estimate": vals(extra["est_fields"]),
               "invoice": vals(extra["inv_fields"]), "damage": {"low": facts["damage"]["low"], "high": facts["damage"]["high"]}}
    try:
        out: ContradictionOut = gateway.structured("contradiction", CONTRADICTION_SYSTEM, contradiction_prompt(payload), ContradictionOut,
                                                   ctx.claim.data_class).data  # type: ignore[assignment]
    except (LLMUnavailable, LLMInvalidOutput, PrivacyGateBlocked) as exc:
        log.info("semantic contradiction check skipped: %s", exc)
        return []
    return [{"category": CheckCategory.SEMANTIC, "code": "SEMANTIC_CONTRADICTION", "status": CheckStatus.WARN,
             "severity": c.severity if c.severity != "HIGH" else Severity.MEDIUM,
             "params": {"description": {"id": c.description_id, "en": c.description_en}, "fields": c.fields}, "evidence": [], "source": "LLM"}
            for c in out.contradictions]


def step_assess(ctx: Ctx) -> dict[str, Any]:
    db, claim = ctx.db, ctx.claim
    rules = get_rules()
    files = {f.id: f for f in ctx.active_files()}
    pages = ctx.active_pages()
    docs = ctx.active_documents()
    fields_by_doc: dict[str, list[ExtractedField]] = {}
    for f in db.scalars(select(ExtractedField).where(ExtractedField.document_id.in_([d.id for d in docs] or [""]))):
        fields_by_doc.setdefault(f.document_id, []).append(f)
    rule_versions: dict[str, int] = {}
    checks: list[dict[str, Any]] = []

    # 1. per-document checks (recomputed from current field values -> officer corrections take effect)
    for doc in docs:
        checks.extend(document_checks(doc, fields_by_doc.get(doc.id, []), ctx.business, ctx.today))

    # 2. classification / quality / completeness checks
    for p in pages:
        if (p.class_scores or {}).get("_declared_mismatch"):
            f = files[p.file_id]
            checks.append({"category": CheckCategory.CLASSIFICATION, "code": "DECLARED_TYPE_MISMATCH", "status": CheckStatus.WARN, "severity": Severity.LOW,
                           "params": {"declared": f.declared_type, "detected": p.page_class}, "evidence": [{"page_id": p.id}]})
        elif p.class_confidence is not None and p.class_confidence < 0.6 and p.page_class not in PHOTO_TYPES:
            checks.append({"category": CheckCategory.CLASSIFICATION, "code": "LOW_CLASSIFICATION_CONFIDENCE", "status": CheckStatus.INFO, "severity": Severity.LOW,
                           "params": {"page": p.page_index + 1, "confidence": p.class_confidence}, "evidence": [{"page_id": p.id}]})
        if p.needs_retake and not files[p.file_id].retake_dismissed:
            for issue in (p.quality or {}).get("issues", []):
                if issue["severity"] == "fail":
                    checks.append({"category": CheckCategory.QUALITY, "code": issue["code"], "status": CheckStatus.WARN, "severity": Severity.MEDIUM,
                                   "params": {"item": {"id": files[p.file_id].original_filename, "en": files[p.file_id].original_filename},
                                              "value": issue["value"]}, "evidence": [{"page_id": p.id}]})
        if p.duplicate_of_page_id:
            checks.append({"category": CheckCategory.DUPLICATE, "code": "DUP_PAGE_SAME_CLAIM", "status": CheckStatus.INFO, "severity": Severity.LOW,
                           "params": {}, "evidence": [{"page_id": p.id}, {"page_id": p.duplicate_of_page_id}]})
    checklist = claim.checklist_status or {"items": [], "summary": {}}
    for item in checklist.get("items", []):
        if item["status"] == "MISSING":
            if item["required"]:
                checks.append({"category": CheckCategory.COMPLETENESS, "code": "DOC_MISSING", "status": CheckStatus.FAIL if item["blocking"] else CheckStatus.WARN,
                               "severity": Severity.HIGH if item["blocking"] else Severity.LOW, "params": {"item": item["label"]}, "evidence": []})
        elif item["status"] in ("SATISFIED", "SATISFIED_BY_SYSTEM") and item["required"] and item["blocking"]:
            pass
    if checklist.get("summary", {}).get("complete"):
        checks.append({"category": CheckCategory.COMPLETENESS, "code": "CHECKLIST_COMPLETE", "status": CheckStatus.PASS, "severity": Severity.LOW, "params": {}, "evidence": []})
    pstate = ctx.state.get("policy") or {}
    if pstate.get("from_cache"):
        checks.append({"category": CheckCategory.COVERAGE, "code": "COV_POLICY_FROM_CACHE", "status": CheckStatus.INFO, "severity": Severity.LOW,
                       "params": {"fetched_at": pstate.get("fetched_at")}, "evidence": []})

    # 3. damage: findings -> cost range, consistency with narrative and workshop documents
    est_doc = next((d for d in docs if d.doc_type == "INVOICE"), None) or next((d for d in docs if d.doc_type == "REPAIR_ESTIMATE"), None)
    est_items = []
    if est_doc is not None:
        li = next((f for f in fields_by_doc.get(est_doc.id, []) if f.field_name == "line_items"), None)
        est_items = li.value if li is not None and isinstance(li.value, list) else []
    stnk_any = _best_fields(docs, fields_by_doc, "STNK")
    vehicle, _, _ = match_vehicle(claim.policy, stnk_any)
    make = (vehicle.make if vehicle else None) or _v(stnk_any, "make")
    vmodel = (vehicle.model if vehicle else None) or _v(stnk_any, "model")
    year = (vehicle.year if vehicle else None) or _v(stnk_any, "year")
    damage, damage_checks = damage_summary(ctx, pages, files, est_items, est_doc.doc_type if est_doc else None, make, vmodel, year)
    checks.extend(damage_checks)

    # 4. facts + decision tables
    facts, ev, extra = build_facts(ctx, docs, fields_by_doc, pages, files, damage, checks)
    if damage.get("high") and extra["workshop_total"] and claim.claim_type != ClaimType.MOTOR_TPL:
        rng = {"id": f"{damage['low']:,}–{damage['high']:,}".replace(",", "."), "en": f"{damage['low']:,}–{damage['high']:,}"}
        if extra["workshop_total"] > damage["high"] * 1.25:
            checks.append({"category": CheckCategory.DAMAGE, "code": "ESTIMATE_ABOVE_PHOTO_RANGE", "status": CheckStatus.WARN, "severity": Severity.MEDIUM,
                           "params": {"estimate": extra["workshop_total"], "range": rng}, "evidence": _ev_field(extra["inv_fields"].get("total") or extra["est_fields"].get("total"))})
        elif extra["workshop_total"] >= damage["low"] * 0.75:
            checks.append({"category": CheckCategory.DAMAGE, "code": "ESTIMATE_WITHIN_PHOTO_RANGE", "status": CheckStatus.PASS, "severity": Severity.LOW, "params": {}, "evidence": []})
    if facts["damage"]["share_of_value"] is not None and ctx.settings.p1_features and facts["damage"]["share_of_value"] >= float(ctx.business.get("total_loss_threshold", 0.75)):
        checks.append({"category": CheckCategory.DAMAGE, "code": "TOTAL_LOSS_INDICATOR", "status": CheckStatus.WARN, "severity": Severity.MEDIUM,
                       "params": {"cost": damage.get("high"), "share": facts["damage"]["share_of_value"]}, "evidence": []})
    if facts["integrity"]["missing_metadata"]:
        checks.append({"category": CheckCategory.INTEGRITY, "code": "META_MISSING", "status": CheckStatus.INFO, "severity": Severity.LOW,
                       "params": {"count": facts["integrity"]["missing_metadata"]}, "evidence": []})

    for key in CHECK_RULE_KEYS:
        rows, version = rules.collect(db, key, facts)
        rule_versions[key] = version
        for r in rows:
            if not r.get("code"):
                continue
            meta = ev.get(r["code"])
            params = dict(meta["params"])
            if r.get("extension"):
                params["extension"] = r["extension"]
            checks.append({"category": CheckCategory.COVERAGE if key == "coverage" else CheckCategory.CONSISTENCY, "code": r["code"],
                           "status": r.get("status", "WARN"), "severity": r.get("severity", "MEDIUM"), "hard": bool(r.get("hard")),
                           "params": params, "evidence": meta["evidence"], "rule_key": key, "rule_version": version, "source": "RULES"})
    rule_versions["sim_class"] = rules.evaluate(db, "sim_class", {})[1]
    checks.extend(_contradictions(ctx, facts, extra))

    flags: list[dict[str, Any]] = []
    for key in FLAG_RULE_KEYS:
        rows, version = rules.collect(db, key, facts)
        rule_versions[key] = version
        for r in rows:
            if not r.get("code"):
                continue
            meta = ev.get(r["code"])
            category = FlagCategory.INTEGRITY if key == "integrity" else (FlagCategory.ANOMALY if r["code"].startswith("ANOMALY") else
                                                                         FlagCategory.LINK if r["code"].startswith("LINK") else FlagCategory.RED_FLAG)
            if r["code"] in ("PHOTO_REUSED_OTHER_CLAIM", "DOC_REUSED_OTHER_CLAIM"):
                category = FlagCategory.DUPLICATE
            flags.append({"category": category, "code": r["code"], "severity": r.get("severity", "MEDIUM"), "weight": float(r.get("weight") or 0),
                          "critical": bool(r.get("critical")), "params": meta["params"], "evidence": meta["evidence"], "rule_key": key})
    flags = persist_flags(ctx, flags)
    score = fraud_svc.fraud_score(flags)
    critical = sum(1 for f in flags if f.get("critical") and f.get("status") != FlagStatus.DISMISSED)
    facts["fraud"] = {"score": score, "critical_flags": critical}

    # 5. payable
    payable = compute_payable(db, claim, claim.policy, damage.get("low"), damage.get("high"), facts["claim"]["loss_kind"],
                              extra["workshop_total"], extra["vehicle_value"])
    rule_versions["deductible"] = rules.evaluate(db, "deductible", {})[1]
    facts["amounts"].update(net_low=payable["net_low"], net_high=payable["net_high"])
    # CL-FR-83: surveyor when damage confidence is low or the value is high (advisory; the officer assigns)
    if claim.peril != Peril.THEFT and not db.scalar(select(SurveyAssignment.id).where(SurveyAssignment.claim_id == claim.id).limit(1)):
        reasons = []
        conf = damage.get("confidence")
        if conf is not None and conf < float(ctx.business.get("surveyor_confidence_threshold", 0.6)) or (not damage.get("findings") and facts["photos"]["count"]):
            reasons.append({"id": "keyakinan penilaian kerusakan rendah", "en": "low damage-assessment confidence"})
        if (payable["net_high"] or 0) >= int(ctx.business.get("surveyor_value_threshold", 50_000_000)):
            reasons.append({"id": "nilai klaim tinggi", "en": "high claim value"})
        if reasons:
            checks.append({"category": CheckCategory.DAMAGE, "code": "SURVEY_RECOMMENDED", "status": CheckStatus.INFO, "severity": Severity.LOW,
                           "params": {"reason": {"id": ", ".join(r["id"] for r in reasons), "en": ", ".join(r["en"] for r in reasons)}}, "evidence": []})
    facts["coverage"] = {"hard_fail": any(c.get("hard") and c["status"] == CheckStatus.FAIL for c in checks)}
    countable = [c for c in checks if c["category"] not in (CheckCategory.COMPLETENESS, CheckCategory.QUALITY)]
    facts["checks"] = {"fail_count": sum(1 for c in countable if c["status"] == CheckStatus.FAIL and not c.get("hard")),
                       "warn_count": sum(1 for c in countable if c["status"] == CheckStatus.WARN)
                       + sum(1 for c in checks if c["code"] == "DOC_MISSING" and c["status"] == CheckStatus.WARN)}
    persist_checks(ctx, checks)

    # 6. recommendation
    decision, version = rules.first(db, "recommendation", facts)
    rule_versions["recommendation"] = version
    status = decision.get("status") or RecommendationStatus.REQUIRES_REVIEW
    party = db.get(Party, claim.claimant_party_id) if claim.claimant_party_id else None
    names = [n for n in (party.name if party else None, claim.driver_name, claim.policy.insured_name if claim.policy else None) if n]
    rec = rec_svc.build(db, status=status, next_code=decision.get("next_step") or "STANDARD_REVIEW", facts=facts, checks=checks, flags=flags,
                        checklist=checklist, data_class=claim.data_class, names=names)
    facts["recommendation"] = {"status": status}
    routing_rows, version = rules.collect(db, "routing", facts)
    rule_versions["routing"] = version
    for key in ("severity",):
        rule_versions[key] = rules.evaluate(db, key, {})[1]

    db.execute(update(Recommendation).where(Recommendation.claim_id == claim.id, Recommendation.is_current.is_(True)).values(is_current=False))
    model_versions = {**ocr_versions(), "embedding": get_embedder().name, "damage": ctx.state.get("damage_model"),
                      "extractor": "rules-1.2", "llm": {k: v for k, v in (rec.get("narrative_meta") or {}).items()}}
    routing = apply_routing(db, claim, routing_rows, payable["net_high"], score)
    db.add(Recommendation(
        claim_id=claim.id, run_id=ctx.run.id, status=status, raw_confidence=rec["raw_confidence"], confidence=rec["confidence"],
        damage_low=damage.get("low"), damage_high=damage.get("high"), gross_low=payable["gross_low"], gross_high=payable["gross_high"],
        net_payable_low=payable["net_low"], net_payable_high=payable["net_high"], deductible=payable["deductible_high"], fraud_score=score,
        reasons=rec["reasons"], next_step=rec["next_step"], narrative=rec["narrative"], narrative_source=rec["narrative_source"],
        payable_breakdown={**payable, "damage": damage.get("cost")}, routing=routing, facts=facts, model_versions=model_versions,
        rule_versions=rule_versions, is_current=True,
    ))
    ctx.run.model_versions, ctx.run.rule_versions = model_versions, rule_versions

    # 7. denormalised fields for queues
    claim.recommendation_status, claim.recommendation_confidence, claim.fraud_score = status, rec["confidence"], score
    claim.damage_low, claim.damage_high = damage.get("low"), damage.get("high")
    claim.net_payable_low, claim.net_payable_high = payable["net_low"], payable["net_high"]
    if claim.status == ClaimStatus.PROCESSING:
        waiting_customer = status == RecommendationStatus.REQUEST_MORE_INFO and (facts["completeness"]["missing_required"] or facts["completeness"]["needs_retake"])
        set_status(db, claim, ClaimStatus.AWAITING_DOCUMENTS if waiting_customer else ClaimStatus.TRIAGED, None, f"triage: {status}")
        ctx.put_state("transitioned", True)
    return {"recommendation": status, "confidence": rec["confidence"], "fraud_score": score, "checks": len(checks), "flags": len(flags)}


def step_notify(ctx: Ctx) -> dict[str, Any]:
    from app.models import MessageDraft
    from app.services import webhooks
    from app.services.checklist import missing_items, retake_items
    from app.services.messages import draft_message

    claim = ctx.claim
    if ctx.state.get("transitioned"):
        webhooks.emit(ctx.db, "claim.triaged", claim)
    if claim.status == ClaimStatus.AWAITING_DOCUMENTS:
        open_draft = ctx.db.scalar(select(MessageDraft).where(MessageDraft.claim_id == claim.id, MessageDraft.status == "DRAFT"))
        if open_draft is None:
            cl = claim.checklist_status or {"items": []}
            missing = [i["label"] for i in missing_items(cl, include_nonblocking=False)]
            retakes = [i["label"] for i in retake_items(cl)]
            if missing:
                draft_message(ctx.db, claim, "MISSING_DOCUMENTS", None, items=missing)
            elif retakes:
                draft_message(ctx.db, claim, "RETAKE_REQUEST", None, items=retakes)
    claim.pipeline_status = PipelineStatus.DONE
    claim.pipeline_error = None
    return {}
