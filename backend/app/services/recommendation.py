"""Recommendation (CL-FR-70/71): status from the decision table, calibrated confidence, damage range, net payable,
top-3 reasons linked to evidence and a concrete next step. Gemini only writes the explanation text."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from app.enums import SEVERITY_RANK, CheckStatus, FlagStatus, RecommendationStatus, Severity
from app.i18n import NEXT_STEPS, RECOMMENDATION_TITLES, bilingual, code_text
from app.llm.gateway import LLMInvalidOutput, LLMUnavailable, get_gateway
from app.llm.privacy import PrivacyGateBlocked, scrub
from app.llm.prompts import NARRATIVE_SYSTEM, NarrativeOut, narrative_prompt
from app.normalize.money import format_idr_short
from app.services.calibration import calibrator

log = logging.getLogger(__name__)

POSITIVE_PRIORITY = [
    "NARRATIVE_DAMAGE_CONSISTENT", "VEHICLE_IDS_MATCH_POLICY", "PLATE_MATCH_PHOTO_STNK", "COV_PERIL_COVERED",
    "COV_WITHIN_PERIOD", "ESTIMATE_WITHIN_PHOTO_RANGE", "ARITH_OK", "NAME_MATCH_KTP_POLICY", "COV_SIM_VALID",
    "CHECKLIST_COMPLETE", "NO_RED_FLAGS", "TERBILANG_MATCH",
]


def _sev(item: dict[str, Any]) -> int:
    return SEVERITY_RANK.get(Severity(item.get("severity", "LOW")), 1)


def raw_confidence(status: str, facts: dict[str, Any], checks: list[dict[str, Any]], flags: list[dict[str, Any]]) -> float:
    ext = facts["extraction"].get("min_key_confidence")
    ext = 0.5 if ext is None else ext
    if facts["extraction"].get("missing_key_fields"):
        ext *= 0.7
    dmg_conf = facts["damage"].get("confidence")
    dmg = dmg_conf if dmg_conf is not None else (1.0 if not facts["damage"].get("applicable", True) else 0.4)
    complete = 1.0 if not facts["completeness"].get("missing_required") else 0.6
    warns = sum(1 for c in checks if c["status"] == CheckStatus.WARN and c["category"] not in ("COMPLETENESS", "QUALITY"))
    fails = sum(1 for c in checks if c["status"] == CheckStatus.FAIL and not c.get("hard"))
    penalty = min(0.6, 0.06 * warns + 0.12 * fails)
    if status in (RecommendationStatus.FAST_TRACK_APPROVE, RecommendationStatus.REQUIRES_REVIEW):
        value = 0.35 + 0.65 * ext * dmg * complete - penalty
    elif status == RecommendationStatus.LIKELY_NOT_COVERED:
        value = 0.65 + 0.3 * ext
    elif status == RecommendationStatus.REFER_TO_INVESTIGATION:
        score = facts["fraud"].get("score") or 0
        value = 0.5 + 0.45 * score / 100 + (0.1 if facts["fraud"].get("critical_flags") else 0)
    else:  # REQUEST_MORE_INFO: missing documents are deterministic; an unknown policy number less so
        value = 0.92 if facts["completeness"].get("missing_required") or facts["completeness"].get("needs_retake") else 0.75
    return round(max(0.05, min(0.99, value)), 4)


def _reason(item: dict[str, Any], polarity: str) -> dict[str, Any]:
    text = code_text(item["code"], item.get("params") or {})
    return {"code": item["code"], "polarity": polarity, "severity": item.get("severity", "LOW"),
            "title": text["title"], "message": text["message"], "evidence": item.get("evidence") or [], "source": item.get("source", "check")}


def top_reasons(status: str, checks: list[dict[str, Any]], flags: list[dict[str, Any]]) -> list[dict[str, Any]]:
    open_flags = [f for f in flags if f.get("status") != FlagStatus.DISMISSED]
    negatives_checks = sorted([c for c in checks if c["status"] in (CheckStatus.FAIL, CheckStatus.WARN)],
                              key=lambda c: (c.get("hard", False), c["status"] == CheckStatus.FAIL, _sev(c)), reverse=True)
    negatives_flags = sorted(open_flags, key=lambda f: (f.get("critical", False), float(f.get("weight") or 0)), reverse=True)
    passes = {c["code"]: c for c in checks if c["status"] == CheckStatus.PASS}
    if "PLATE_MATCH_STNK_POLICY" in passes and "CHASSIS_MATCH_STNK_POLICY" in passes:
        merged = dict(passes["PLATE_MATCH_STNK_POLICY"], code="VEHICLE_IDS_MATCH_POLICY", params={})
        merged["evidence"] = (passes["PLATE_MATCH_STNK_POLICY"].get("evidence") or []) + (passes["CHASSIS_MATCH_STNK_POLICY"].get("evidence") or [])
        passes["VEHICLE_IDS_MATCH_POLICY"] = merged
    if not open_flags:
        passes["NO_RED_FLAGS"] = {"code": "NO_RED_FLAGS", "severity": "LOW", "params": {}, "evidence": []}
    positives = [passes[c] for c in POSITIVE_PRIORITY if c in passes]

    if status == RecommendationStatus.LIKELY_NOT_COVERED:
        picked = [_reason(c, "-") for c in negatives_checks if c.get("hard")][:3]
        picked += [_reason(c, "-") for c in negatives_checks if not c.get("hard")][: 3 - len(picked)]
    elif status == RecommendationStatus.REFER_TO_INVESTIGATION:
        picked = [dict(_reason(f, "-"), source="flag") for f in negatives_flags[:3]]
        picked += [_reason(c, "-") for c in negatives_checks][: 3 - len(picked)]
    elif status == RecommendationStatus.REQUEST_MORE_INFO:
        order = sorted(negatives_checks, key=lambda c: (c["category"] not in ("COMPLETENESS", "QUALITY"), c["code"] != "COV_POLICY_NOT_FOUND"))
        picked = [_reason(c, "-") for c in order[:3]]
    elif status == RecommendationStatus.REQUIRES_REVIEW:
        negs = [_reason(c, "-") for c in negatives_checks[:2]] + [dict(_reason(f, "-"), source="flag") for f in negatives_flags[:1]]
        negs = negs[:2]
        picked = [_reason(p, "+") for p in positives[: 3 - len(negs)]] + negs
    else:
        picked = [_reason(p, "+") for p in positives[:3]]
    return picked[:3]


def next_step(code: str, checks: list[dict[str, Any]], flags: list[dict[str, Any]], checklist: dict[str, Any], facts: dict[str, Any]) -> dict[str, Any]:
    params: dict[str, Any] = {}
    negatives = sorted([c for c in checks if c["status"] in (CheckStatus.FAIL, CheckStatus.WARN)],
                       key=lambda c: (c["status"] == CheckStatus.FAIL, _sev(c)), reverse=True)
    if code in ("REVIEW_WARNINGS", "RESOLVE_FAILED_CHECKS"):
        lines_check = next((c for c in negatives if c["code"] == "ESTIMATE_LINES_NOT_VISIBLE"), None)
        if lines_check is not None and (negatives[0]["code"] == "ESTIMATE_LINES_NOT_VISIBLE" or code == "REVIEW_WARNINGS"):
            code, params = "VERIFY_ESTIMATE_LINES", {"lines": lines_check["params"].get("lines")}
        else:
            params = {"detail": [code_text(c["code"], c.get("params"))["title"] for c in negatives[:2]]}
    elif code == "REQUEST_MISSING_DOCS":
        params = {"detail": [i["label"] for i in checklist.get("items", []) if i["status"] == "MISSING" and i["blocking"]]}
    elif code == "REQUEST_RETAKE":
        params = {"detail": [i["label"] for i in checklist.get("items", []) if i["status"] == "NEEDS_RETAKE"]}
    elif code in ("REFER_SIU", "REVIEW_RISK_SIGNALS"):
        open_flags = sorted([f for f in flags if f.get("status") != FlagStatus.DISMISSED], key=lambda f: float(f.get("weight") or 0), reverse=True)
        params = {"detail": [code_text(f["code"], f.get("params"))["title"] for f in open_flags[:2]]}
    elif code == "SUPERVISOR_REVIEW_DECLINE":
        params = {"detail": [code_text(c["code"], c.get("params"))["title"] for c in negatives if c.get("hard")][:2]}
    elif code == "COMPLETE_KEY_FIELDS":
        params = {"detail": sorted({str(c["params"].get("field")) for c in checks if c["code"] == "FIELD_MISSING"})}
    template = NEXT_STEPS.get(code) or NEXT_STEPS["STANDARD_REVIEW"]
    return {"code": code, "params": params, "text": bilingual(template, params)}


def _range(low: int | None, high: int | None, locale: str) -> str:
    if low is None or high is None:
        return "-"
    return f"{format_idr_short(low, locale)}–{format_idr_short(high, locale)}"


def template_narrative(status: str, confidence: float, damage: tuple[int | None, int | None], net: tuple[int | None, int | None],
                       reasons: list[dict[str, Any]], step: dict[str, Any]) -> dict[str, str]:
    out = {}
    for loc in ("id", "en"):
        title = RECOMMENDATION_TITLES[status][loc]
        rs = "; ".join(r["message"][loc].rstrip(".") for r in reasons) or ("-" if loc == "en" else "-")
        if loc == "id":
            out[loc] = (f"{title} (keyakinan {confidence * 100:.0f}%). Estimasi kerusakan {_range(*damage, loc)}, nilai bersih setelah "
                        f"risiko sendiri {_range(*net, loc)}. Alasan utama: {rs}. Langkah berikut: {step['text'][loc]}.")
        else:
            out[loc] = (f"{title} ({confidence * 100:.0f}% confidence). Estimated damage {_range(*damage, loc)}, net payable after "
                        f"deductible {_range(*net, loc)}. Main reasons: {rs}. Next step: {step['text'][loc]}.")
    return out


def llm_narrative(status: str, confidence: float, facts: dict[str, Any], reasons: list[dict[str, Any]], step: dict[str, Any],
                  data_class: str, names: list[str]) -> tuple[dict[str, str] | None, dict[str, Any]]:
    gateway = get_gateway()
    if not gateway.enabled():
        return None, {}
    findings = {
        "recommendation": status, "confidence": round(confidence, 2),
        "damage_range_idr": [facts["damage"].get("low"), facts["damage"].get("high")],
        "net_payable_idr": [facts["amounts"].get("net_low"), facts["amounts"].get("net_high")],
        "fraud_score": facts["fraud"].get("score"),
        "reasons": [{"code": r["code"], "polarity": r["polarity"], "text": r["message"]["en"]} for r in reasons],
        "next_step": step["text"]["en"],
    }
    text, scrubbed = scrub(narrative_prompt(findings), names)
    try:
        result = gateway.structured("narrative", NARRATIVE_SYSTEM, text, NarrativeOut, data_class)
    except (LLMUnavailable, LLMInvalidOutput, PrivacyGateBlocked) as exc:
        log.info("narrative falls back to template: %s", exc)
        return None, {"error": exc.__class__.__name__}
    data: NarrativeOut = result.data  # type: ignore[assignment]
    return {"id": data.narrative_id, "en": data.narrative_en}, {"model": result.model, "scrubbed": scrubbed}


def build(db: Session, *, status: str, next_code: str, facts: dict[str, Any], checks: list[dict[str, Any]], flags: list[dict[str, Any]],
          checklist: dict[str, Any], data_class: str, names: list[str]) -> dict[str, Any]:
    raw = raw_confidence(status, facts, checks, flags)
    conf = calibrator.calibrate(db, status, raw)
    reasons = top_reasons(status, checks, flags)
    step = next_step(next_code, checks, flags, checklist, facts)
    narrative, meta = llm_narrative(status, conf, facts, reasons, step, data_class, names)
    source = "LLM" if narrative else "TEMPLATE"
    if narrative is None:
        narrative = template_narrative(status, conf, (facts["damage"].get("low"), facts["damage"].get("high")),
                                       (facts["amounts"].get("net_low"), facts["amounts"].get("net_high")), reasons, step)
    return {"status": status, "raw_confidence": raw, "confidence": conf, "reasons": reasons, "next_step": step,
            "narrative": narrative, "narrative_source": source, "narrative_meta": meta}
