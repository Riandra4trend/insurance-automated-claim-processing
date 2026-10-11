"""Fraud and anomaly signals (CL-FR-60..64). Flags carry reason codes and feed a score that can route a claim to
investigation; nothing here can decline a claim."""
from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

import numpy as np
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.enums import ClaimStatus, FlagStatus
from app.models import Claim, Party, Vehicle
from app.normalize.names import name_similarity


def fraud_score(flags: list[dict[str, Any]]) -> float:
    """Noisy-OR of flag weights (0..100): independent signals reinforce each other without exceeding 100."""
    keep = 1.0
    for f in flags:
        if f.get("status") == FlagStatus.DISMISSED:
            continue
        keep *= 1 - min(max(float(f.get("weight") or 0), 0.0), 100.0) / 100.0
    return round(100 * (1 - keep), 1)


def claims_last_12m(db: Session, claim: Claim, incident: date | None, chassis: str | None, history: list[Any]) -> tuple[int, list[str]]:
    if incident is None:
        return 0, []
    start = incident - timedelta(days=365)
    conds = []
    if claim.policy_id:
        conds.append(Claim.policy_id == claim.policy_id)
    if claim.policy_number:
        conds.append(Claim.policy_number == claim.policy_number)
    party = db.get(Party, claim.claimant_party_id) if claim.claimant_party_id else None
    if party and party.nik_hash:
        same_people = select(Party.id).where(Party.nik_hash == party.nik_hash)
        conds.append(Claim.claimant_party_id.in_(same_people))
    if chassis:
        conds.append(Claim.vehicle_id.in_(select(Vehicle.id).where(Vehicle.chassis_number == chassis)))
    numbers: set[str] = set()
    if conds:
        rows = db.scalars(select(Claim).where(or_(*conds), Claim.id != claim.id, Claim.incident_date >= start,
                                              Claim.incident_date < incident, Claim.status != ClaimStatus.WITHDRAWN)).all()
        numbers |= {c.claim_number for c in rows}
    for h in history or []:
        if h.incident_date and start <= h.incident_date < incident and (h.status or "").upper() not in ("WITHDRAWN", "CANCELLED"):
            numbers.add(h.claim_number)
    return len(numbers), sorted(numbers)


def shared_contacts(db: Session, claim: Claim) -> dict[str, Any]:
    """Same payout bank account / phone used by unrelated claimants (different NIK and dissimilar name)."""
    party = db.get(Party, claim.claimant_party_id) if claim.claimant_party_id else None
    result = {"bank_unrelated": 0, "phone_unrelated": 0, "bank_claims": [], "phone_claims": []}
    if party is None:
        return result
    for attr, key in (("bank_account_hash", "bank"), ("phone_hash", "phone")):
        value = getattr(party, attr)
        if not value:
            continue
        others = db.execute(
            select(Party, Claim).join(Claim, Claim.claimant_party_id == Party.id)
            .where(getattr(Party, attr) == value, Party.id != party.id, Claim.id != claim.id)
        ).all()
        unrelated_people: set[str] = set()
        claims: set[str] = set()
        for other, other_claim in others:
            if party.nik_hash and other.nik_hash == party.nik_hash:
                continue
            if (name_similarity(party.name, other.name) or 0) >= 80:
                continue
            unrelated_people.add(other.nik_hash or other.id)
            claims.add(other_claim.claim_number)
        result[f"{key}_unrelated"] = len(unrelated_people)
        result[f"{key}_claims"] = sorted(claims)
    return result


def peer_anomaly(db: Session, claim: Claim, make: str | None, model: str | None, amount: int | None) -> dict[str, Any] | None:
    """Robust z-score of log(amount) against peer claims (same model, else same make). P1 (CL-FR-61)."""
    if not amount or amount <= 0:
        return None
    rows = db.execute(select(Claim.historical_amount, Claim.approved_amount, Claim.historical_meta).where(
        Claim.id != claim.id, or_(Claim.historical_amount.is_not(None), Claim.approved_amount.is_not(None)))).all()
    peers: dict[str, list[float]] = {"model": [], "make": [], "all": []}
    for hist, approved, meta in rows:
        value = hist or approved
        if not value or value <= 0:
            continue
        meta = meta or {}
        peers["all"].append(math.log(value))
        if make and (meta.get("make") or "").upper() == make.upper():
            peers["make"].append(math.log(value))
            if model and (meta.get("model") or "").upper() in model.upper():
                peers["model"].append(math.log(value))
    for group in ("model", "make"):  # comparing across makes is not a meaningful peer group
        values = peers[group]
        if len(values) >= 15:
            arr = np.asarray(values)
            med = float(np.median(arr))
            mad = float(np.median(np.abs(arr - med))) * 1.4826 or 0.25
            z = (math.log(amount) - med) / mad
            score = 1 / (1 + math.exp(-1.5 * (z - 2.5)))
            label = {"model": f"{make} {model}", "make": make or "-", "all": "all claims"}[group]
            return {"score": round(score, 3), "z": round(z, 2), "peer_group": label, "n": len(values), "median": int(math.exp(med))}
    return None
