"""Operational dashboard (CL-FR-92) + PRD goal metrics: volume, cycle time, % triaged automatically, triage
latency p95, override rate, extraction accuracy, flag hit rate, damage-estimate accuracy, STP readiness."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from typing import Any

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import utcnow
from app.enums import SIU_CLOSED, ClaimStatus, DecisionStatus, FieldStatus, SIUStatus
from app.models import Claim, Decision, ExtractedField, FieldCorrection, PipelineRun, PriceListGap, Recommendation, SIUCase


def _pct(values: list[float], q: float) -> float | None:
    return round(float(np.percentile(values, q)), 2) if values else None


def metrics(db: Session, days: int = 30) -> dict[str, Any]:
    since = utcnow() - timedelta(days=days)
    claims = db.scalars(select(Claim).where(Claim.is_historical.is_(False), Claim.created_at >= since)).all()
    submitted = [c for c in claims if c.submitted_at]
    by_day = Counter(c.submitted_at.date().isoformat() for c in submitted)
    status_counts = Counter(c.status for c in claims)

    triaged = [c for c in submitted if c.triaged_at]
    latency_min = [(c.triaged_at - c.submitted_at).total_seconds() / 60 for c in triaged]
    auto = [c for c in submitted if c.recommendation_status is not None]
    decided = [c for c in submitted if c.decided_at]
    cycle_h = [(c.decided_at - c.submitted_at).total_seconds() / 3600 for c in decided]
    handling_min = [(c.decided_at - c.first_opened_at).total_seconds() / 60 for c in decided if c.first_opened_at]

    decisions = db.scalars(select(Decision).where(Decision.created_at >= since, Decision.agrees_with_recommendation.is_not(None),
                                                 Decision.status != DecisionStatus.SUPERSEDED)).all()
    overrides = [d for d in decisions if d.agrees_with_recommendation is False]
    by_rec = Counter(d.recommendation_status for d in decisions)
    override_by_rec = Counter(d.recommendation_status for d in overrides)

    reviewed = db.scalar(select(func.count(ExtractedField.id)).where(ExtractedField.updated_at >= since, ExtractedField.is_key_field.is_(True),
                                                                     ExtractedField.status.in_([FieldStatus.ACCEPTED, FieldStatus.CORRECTED]))) or 0
    corrected = db.scalar(select(func.count(FieldCorrection.id)).where(FieldCorrection.created_at >= since)) or 0
    cases = db.scalars(select(SIUCase).where(SIUCase.opened_at >= since)).all()
    closed = [c for c in cases if c.status in {s.value for s in SIU_CLOSED}]
    confirmed = [c for c in closed if c.status in (SIUStatus.CONFIRMED_FRAUD, SIUStatus.CONFIRMED_LEAKAGE)]

    # damage estimate accuracy: approved amount within +-20% of the range midpoint (PRD goal >= 70%)
    accuracy_hits = accuracy_n = 0
    for c in decided:
        if c.status == ClaimStatus.APPROVED and c.approved_amount and c.damage_low and c.damage_high:
            mid = (c.damage_low + c.damage_high) / 2
            accuracy_n += 1
            accuracy_hits += abs(mid - c.approved_amount) / max(c.approved_amount, 1) <= 0.20

    complete_at_submit = 0
    for c in submitted:
        summary = (c.checklist_status or {}).get("summary") or {}
        complete_at_submit += bool(summary.get("complete"))

    # straight-through readiness (P2): fast-track agreement over the last 90 days (gate: >= 98% before enabling)
    stp_since = utcnow() - timedelta(days=90)
    stp = db.scalars(select(Decision).where(Decision.created_at >= stp_since, Decision.recommendation_status == "FAST_TRACK_APPROVE",
                                           Decision.agrees_with_recommendation.is_not(None))).all()
    stp_rate = sum(1 for d in stp if d.agrees_with_recommendation) / len(stp) if stp else None

    runs = db.scalars(select(PipelineRun).where(PipelineRun.started_at >= since, PipelineRun.kind == "TRIAGE", PipelineRun.duration_ms.is_not(None))).all()
    run_ms = [r.duration_ms for r in runs]
    gaps = db.scalar(select(func.count(PriceListGap.id)).where(PriceListGap.resolved.is_(False))) or 0
    rec_mix = Counter(r.status for r in db.scalars(select(Recommendation).where(Recommendation.is_current.is_(True), Recommendation.created_at >= since)))
    return {
        "period_days": days,
        "volume": {"created": len(claims), "submitted": len(submitted), "by_day": dict(sorted(by_day.items())), "by_status": dict(status_counts)},
        "triage": {"triaged_automatically_pct": round(100 * len(auto) / len(submitted), 1) if submitted else None,
                   "latency_minutes_p50": _pct(latency_min, 50), "latency_minutes_p95": _pct(latency_min, 95),
                   "pipeline_seconds_p95": round(_pct(run_ms, 95) / 1000, 1) if run_ms else None, "recommendation_mix": dict(rec_mix)},
        "cycle_time_hours": {"p50": _pct(cycle_h, 50), "p90": _pct(cycle_h, 90)},
        "officer_handling_minutes": {"p50": _pct(handling_min, 50), "p90": _pct(handling_min, 90)},
        "overrides": {"decisions": len(decisions), "override_rate_pct": round(100 * len(overrides) / len(decisions), 1) if decisions else None,
                      "by_recommendation": {k: {"decisions": v, "overrides": override_by_rec.get(k, 0)} for k, v in by_rec.items()}},
        "extraction": {"reviewed_key_fields": reviewed, "corrections": corrected,
                       "accuracy_pct": round(100 * (1 - corrected / reviewed), 1) if reviewed else None},
        "fraud": {"referrals": len(cases), "closed": len(closed), "confirmed": len(confirmed),
                  "hit_rate_pct": round(100 * len(confirmed) / len(closed), 1) if closed else None},
        "damage_estimate": {"within_20pct": accuracy_hits, "approved_with_estimate": accuracy_n,
                            "accuracy_pct": round(100 * accuracy_hits / accuracy_n, 1) if accuracy_n else None},
        "completeness": {"complete_at_submission_pct": round(100 * complete_at_submit / len(submitted), 1) if submitted else None},
        "stp_readiness": {"fast_track_decisions_90d": len(stp), "agreement_pct": round(100 * stp_rate, 1) if stp_rate is not None else None,
                          "gate_pct": 98.0, "ready": bool(stp_rate is not None and stp_rate >= 0.98 and len(stp) >= 200)},
        "price_list_gaps_open": gaps,
        "sla": {"breached_open": sum(1 for c in claims if c.sla_breached and c.status in ("TRIAGED", "IN_REVIEW", "PENDING_APPROVAL"))},
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
