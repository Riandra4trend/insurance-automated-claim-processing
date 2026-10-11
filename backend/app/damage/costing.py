"""Repair cost range (CL-FR-33): parts price list (make, model, year) + labour hours x regional rate + paint.

The result is a range (e.g. Rp18M-Rp22M). Missing price-list entries are recorded as gaps (reported weekly)
and lower the confidence instead of silently pricing at zero.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.damage.taxonomy import PARTS
from app.db import utcnow
from app.enums import DAMAGE_SEVERITY_RANK
from app.models import LaborNorm, LaborRate, PriceListGap, PriceListItem

ACTION_RANK = {"REPAINT": 1, "REPAIR": 2, "REPLACE": 3}


@dataclass
class PartCost:
    part: str
    action: str
    severity: str
    confidence: float
    low: int
    high: int
    parts_low: int = 0
    parts_high: int = 0
    labor_low: int = 0
    labor_high: int = 0
    paint: int = 0
    price_source: str | None = None
    gap: bool = False
    finding_ids: list[str] = field(default_factory=list)


@dataclass
class CostEstimate:
    low: int
    high: int
    confidence: float
    parts: list[PartCost]
    gaps: list[str]
    region: str
    vehicle: str

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["parts"] = [asdict(p) for p in self.parts]
        return d


def merge_by_part(findings: list[Any]) -> dict[str, dict[str, Any]]:
    """One entry per part: the most severe finding wins (several photos often show the same dent)."""
    merged: dict[str, dict[str, Any]] = {}
    for f in findings:
        cur = merged.get(f.part)
        rank = (DAMAGE_SEVERITY_RANK.get(f.severity, 0), ACTION_RANK.get(f.repair_action, 0), f.confidence)
        if cur is None or rank > cur["rank"]:
            merged[f.part] = {"part": f.part, "severity": f.severity, "action": f.repair_action, "confidence": f.confidence,
                              "rank": rank, "ids": (cur["ids"] if cur else []) + [f.id]}
        else:
            cur["ids"].append(f.id)
            cur["confidence"] = max(cur["confidence"], f.confidence)
    return merged


def _price(db: Session, make: str | None, model: str | None, year: int | None, part: str) -> tuple[PriceListItem | None, str]:
    make_u, model_u = (make or "").upper().strip(), (model or "").upper().strip()
    rows = db.scalars(select(PriceListItem).where(PriceListItem.part == part)).all()
    def year_ok(r: PriceListItem) -> bool:
        return year is None or r.year_from <= year <= r.year_to
    exact = [r for r in rows if r.make.upper() == make_u and r.model != "*" and r.model.upper() in model_u and year_ok(r)]
    if exact:
        return max(exact, key=lambda r: len(r.model)), "EXACT"
    make_any = [r for r in rows if r.make.upper() == make_u and r.model == "*" and year_ok(r)]
    if make_any:
        return make_any[0], "MAKE"
    generic = [r for r in rows if r.make == "*"]
    if generic:
        return generic[0], "GENERIC"
    return None, "NONE"


def _labor(db: Session, group: str, action: str) -> tuple[float, float]:
    row = db.scalar(select(LaborNorm).where(LaborNorm.part_group == group, LaborNorm.action == action)) or db.scalar(
        select(LaborNorm).where(LaborNorm.part_group == "*", LaborNorm.action == action)
    )
    return (row.hours_low, row.hours_high) if row else (1.0, 3.0)


def _rate(db: Session, region: str | None) -> LaborRate | None:
    if region:
        row = db.scalar(select(LaborRate).where(LaborRate.region == region.upper()))
        if row:
            return row
    return db.scalar(select(LaborRate).where(LaborRate.region == "DEFAULT"))


def record_gap(db: Session, make: str, model: str, year: int | None, part: str, claim_id: str) -> None:
    gap = db.scalar(select(PriceListGap).where(PriceListGap.make == make, PriceListGap.model == model,
                                               PriceListGap.year == year, PriceListGap.part == part))
    if gap:
        gap.occurrences += 1
        gap.last_seen_at = utcnow()
        gap.last_claim_id = claim_id
        gap.resolved = False
    else:
        db.add(PriceListGap(make=make, model=model, year=year, part=part, last_claim_id=claim_id))


def estimate_costs(db: Session, findings: list[Any], make: str | None, model: str | None, year: int | None,
                   region: str | None, claim_id: str) -> CostEstimate:
    rate = _rate(db, region)
    rate_hour = rate.rate_per_hour if rate else 150_000
    paint_panel = rate.paint_per_panel if rate else 900_000
    parts: list[PartCost] = []
    gaps: list[str] = []
    for part, info in merge_by_part(findings).items():
        meta = PARTS.get(part, {"group": "PANEL", "panel": True})
        action = info["action"]
        h_low, h_high = _labor(db, meta["group"], action)
        labor_low, labor_high = int(h_low * rate_hour), int(h_high * rate_hour)
        paint = paint_panel if meta.get("panel") else 0
        pc = PartCost(part=part, action=action, severity=info["severity"], confidence=info["confidence"],
                      low=0, high=0, labor_low=labor_low, labor_high=labor_high, finding_ids=info["ids"])
        if action == "REPLACE":
            item, source = _price(db, make, model, year, part)
            pc.price_source = source
            if item is None:
                pc.gap = True
                gaps.append(part)
                record_gap(db, (make or "UNKNOWN").upper(), (model or "UNKNOWN").upper(), year, part, claim_id)
            else:
                pc.parts_low, pc.parts_high = item.price_low, item.price_high
                if source == "GENERIC":
                    pc.parts_high = int(pc.parts_high * 1.25)  # wider range on generic prices
                    record_gap(db, (make or "UNKNOWN").upper(), (model or "UNKNOWN").upper(), year, part, claim_id)
            pc.paint = paint
        elif action == "REPAIR":
            pc.paint = paint
        else:  # REPAINT
            pc.paint = paint
        pc.low = pc.parts_low + pc.labor_low + int(pc.paint * 0.9)
        pc.high = pc.parts_high + pc.labor_high + pc.paint
        parts.append(pc)
    low = sum(p.low for p in parts)
    high = sum(p.high for p in parts)
    conf = (sum(p.confidence for p in parts) / len(parts)) if parts else 0.0
    if gaps:
        conf *= 0.75
    # widen the range when the model is unsure (never narrower than +/-5%)
    spread = max(0.05, 0.25 * (1 - conf))
    low, high = int(low * (1 - spread / 2)), int(high * (1 + spread / 2))
    return CostEstimate(low=_round(low), high=_round(high), confidence=round(conf, 4), parts=parts, gaps=gaps,
                        region=(rate.region if rate else "DEFAULT"), vehicle=f"{make or '?'} {model or '?'} {year or ''}".strip())


def _round(v: int) -> int:
    return int(round(v / 10_000.0)) * 10_000
