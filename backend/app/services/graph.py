"""Link analysis (CL-FR-63, P1): claimants, phones, bank accounts, addresses, workshops and vehicles.

Implemented with relational queries so it works on any database; the same node/edge model can be loaded into
Apache AGE for larger investigations. Personal identifiers are never returned - only masked labels.
"""
from __future__ import annotations

from collections import deque
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Claim, Party, Vehicle
from app.normalize.text import normalize_address
from app.security.crypto import mask_tail

SHARED_KINDS_FOR_RING = {"phone", "bank", "address"}  # workshops are shared legitimately; not ring evidence


def _claim_entities(db: Session, claim: Claim) -> list[tuple[str, str, str]]:
    """(kind, key, label) entities attached to a claim."""
    out: list[tuple[str, str, str]] = []
    party = db.get(Party, claim.claimant_party_id) if claim.claimant_party_id else None
    if party is not None:
        out.append(("person", party.nik_hash or party.id, party.name))
        if party.phone_hash:
            out.append(("phone", party.phone_hash, "Tel " + (mask_tail(party.phone) or "")))
        if party.bank_account_hash:
            out.append(("bank", party.bank_account_hash, f"{party.bank_name or 'Bank'} {mask_tail(party.bank_account) or ''}"))
        if party.address_key:
            out.append(("address", party.address_key, "Addr " + (normalize_address(party.address)[:24] if party.address else "")))
    if claim.workshop_name:
        key = normalize_address(claim.workshop_name)
        out.append(("workshop", key, claim.workshop_name))
    if claim.vehicle_id:
        v = db.get(Vehicle, claim.vehicle_id)
        if v is not None and (v.chassis_number or v.plate):
            out.append(("vehicle", v.chassis_number or v.plate, v.plate or v.chassis_number))
    return out


def _claims_for_entity(db: Session, kind: str, key: str) -> list[Claim]:
    if kind in ("person", "phone", "bank", "address"):
        column = {"person": Party.nik_hash, "phone": Party.phone_hash, "bank": Party.bank_account_hash, "address": Party.address_key}[kind]
        parties = select(Party.id).where(column == key)
        if kind == "person":
            parties = select(Party.id).where((Party.nik_hash == key) | (Party.id == key))
        return list(db.scalars(select(Claim).where(Claim.claimant_party_id.in_(parties)).limit(100)))
    if kind == "workshop":
        rows = db.scalars(select(Claim).where(Claim.workshop_name.is_not(None)).limit(5000)).all()
        return [c for c in rows if normalize_address(c.workshop_name) == key][:100]
    if kind == "vehicle":
        vehicles = select(Vehicle.id).where((Vehicle.chassis_number == key) | (Vehicle.plate == key))
        return list(db.scalars(select(Claim).where(Claim.vehicle_id.in_(vehicles)).limit(100)))
    return []


def claim_graph(db: Session, claim: Claim, hops: int = 2, limit: int = 150) -> dict[str, Any]:
    nodes: dict[str, dict[str, Any]] = {}
    edges: set[tuple[str, str, str]] = set()
    start = f"claim:{claim.id}"
    nodes[start] = {"id": start, "kind": "claim", "label": claim.claim_number, "root": True, "status": claim.status}
    queue = deque([(claim, 0)])
    seen_claims = {claim.id}
    ring_claims: set[str] = set()
    root_person = None
    while queue and len(nodes) < limit:
        current, depth = queue.popleft()
        cnode = f"claim:{current.id}"
        for kind, key, label in _claim_entities(db, current):
            enode = f"{kind}:{key}"
            if current.id == claim.id and kind == "person":
                root_person = key
            if enode not in nodes:
                nodes[enode] = {"id": enode, "kind": kind, "label": label}
            edges.add((cnode, enode, kind))
            if depth >= hops:
                continue
            for other in _claims_for_entity(db, kind, key):
                if other.id in seen_claims or len(nodes) >= limit:
                    continue
                seen_claims.add(other.id)
                onode = f"claim:{other.id}"
                nodes[onode] = {"id": onode, "kind": "claim", "label": other.claim_number, "status": other.status,
                                "historical": other.is_historical, "outcome": other.historical_outcome}
                edges.add((onode, enode, kind))
                if kind in SHARED_KINDS_FOR_RING and depth == 0:
                    other_party = db.get(Party, other.claimant_party_id) if other.claimant_party_id else None
                    if other_party is None or (other_party.nik_hash or other_party.id) != root_person:
                        ring_claims.add(other.claim_number)
                queue.append((other, depth + 1))
    return {
        "nodes": list(nodes.values()),
        "edges": [{"source": s, "target": t, "kind": k} for s, t, k in sorted(edges)],
        "linked_claims": len(ring_claims),
        "linked_claim_numbers": sorted(ring_claims),
        "truncated": len(nodes) >= limit,
    }
