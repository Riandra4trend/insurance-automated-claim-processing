"""Net payable after sum insured, (optional) average clause and deductible (CL-FR-52)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.enums import ClaimType, LossKind
from app.models import Claim, Policy
from app.rules.runtime import get_rules


def _deductible(amount: int, fixed: int, pct: float, minimum: int) -> int:
    if amount <= 0:
        return 0
    if pct > 0:
        return int(max(pct * amount, minimum, fixed))
    return int(fixed)


def compute_payable(
    db: Session,
    claim: Claim,
    policy: Policy | None,
    damage_low: int | None,
    damage_high: int | None,
    loss_kind: str,
    workshop_total: int | None = None,
    vehicle_value: int | None = None,
) -> dict[str, Any]:
    notes: list[str] = []
    basis = "DAMAGE_RANGE"
    if claim.claim_type == ClaimType.MOTOR_TPL:
        if workshop_total:
            low = high = workshop_total
            basis = "THIRD_PARTY_ESTIMATE"
        else:
            low, high = damage_low, damage_high
    elif loss_kind == LossKind.TOTAL and policy is not None:
        value = min(policy.sum_insured, vehicle_value) if vehicle_value else policy.sum_insured
        low = high = value
        basis = "SUM_INSURED" if not vehicle_value or vehicle_value >= policy.sum_insured else "MARKET_VALUE"
    else:
        low, high = damage_low, damage_high
        if low is None and workshop_total:
            low = high = workshop_total
            basis = "WORKSHOP_ESTIMATE"
            notes.append("NO_PHOTO_RANGE")
    if low is None or high is None:
        return {"gross_low": None, "gross_high": None, "net_low": None, "net_high": None, "deductible_low": None,
                "deductible_high": None, "basis": None, "notes": ["NO_AMOUNT_BASIS"]}

    cap = None
    if policy is not None:
        cap = policy.tpl_limit if claim.claim_type == ClaimType.MOTOR_TPL else policy.sum_insured
    if cap:
        if high > cap:
            notes.append("CAPPED_AT_LIMIT")
        low, high = min(low, cap), min(high, cap)

    # Deductible: policy-specific terms first, otherwise the claims-ops decision table.
    rule, _ = get_rules().first(db, "deductible", {"claim": {"type": claim.claim_type, "loss_kind": loss_kind, "peril": claim.peril}})
    fixed, pct, minimum = int(rule.get("fixed") or 0), float(rule.get("pct") or 0), int(rule.get("min") or 0)
    if policy is not None:
        specific = (policy.deductible_rules or {}).get(claim.peril or "") or (policy.deductible_rules or {}).get(loss_kind)
        if specific:
            fixed, pct, minimum = int(specific.get("fixed", 0)), float(specific.get("pct", 0)), int(specific.get("min", 0))
            notes.append("POLICY_DEDUCTIBLE_RULE")
        elif policy.deductible_amount is not None and loss_kind == LossKind.PARTIAL and claim.claim_type != ClaimType.MOTOR_TPL and pct == 0:
            fixed = int(policy.deductible_amount)
            notes.append("POLICY_DEDUCTIBLE")
    d_low, d_high = _deductible(low, fixed, pct, minimum), _deductible(high, fixed, pct, minimum)
    return {
        "gross_low": int(low), "gross_high": int(high),
        "deductible_low": d_low, "deductible_high": d_high,
        "net_low": max(0, int(low) - d_low), "net_high": max(0, int(high) - d_high),
        "basis": basis, "cap": cap, "deductible_rule": {"fixed": fixed, "pct": pct, "min": minimum}, "notes": notes,
    }
