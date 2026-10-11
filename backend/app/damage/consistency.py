"""Damage consistency: narrative vs damage location (CL-FR-35), billed parts vs photos (CL-FR-36),
same vehicle across photos (CL-FR-34)."""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

from app.damage.taxonomy import VIEWPOINT_ZONES, is_hidden, part_from_text, part_zone
from app.normalize.plates import plate_key, plates_similar
from app.normalize.vehicle import COLOR_NEIGHBOURS

NARRATIVE_ZONES: list[tuple[str, tuple[str, ...]]] = [
    ("REAR", ("DITABRAK DARI BELAKANG", "TERTABRAK DARI BELAKANG", "DARI ARAH BELAKANG", "DARI BELAKANG", "REAR-ENDED",
              "REAR ENDED", "HIT FROM BEHIND", "SAAT MUNDUR", "KETIKA MUNDUR", "SEDANG MUNDUR", "WHILE REVERSING", "BACKING INTO",
              "BAGIAN BELAKANG", "BUMPER BELAKANG")),
    ("FRONT", ("MENABRAK", "MENUBRUK", "TABRAKAN DEPAN", "BAGIAN DEPAN", "DARI DEPAN", "HEAD-ON", "CRASHED INTO", "HIT THE",
               "BUMPER DEPAN", "NABRAK")),
    ("LEFT", ("SISI KIRI", "SAMPING KIRI", "BAGIAN KIRI", "LEFT SIDE", "DISEREMPET DARI KIRI")),
    ("RIGHT", ("SISI KANAN", "SAMPING KANAN", "BAGIAN KANAN", "RIGHT SIDE", "DISEREMPET DARI KANAN")),
    ("SIDE", ("DISEREMPET", "SEREMPET", "TERSENGGOL", "SIDESWIPE", "SIDE-SWIPE")),
    ("TOP", ("TERTIMPA POHON", "KEJATUHAN", "POHON TUMBANG", "FALLING TREE", "HUJAN ES", "HAIL")),
]
NON_LOCALIZED = ("BANJIR", "TERENDAM", "FLOOD", "KEBAKARAN", "TERBAKAR", "FIRE", "HURU-HARA", "KERUSUHAN", "RIOT", "DICURI", "HILANG", "THEFT")


def narrative_zones(text: str | None) -> set[str] | None:
    """Expected impact zones; None when the narrative does not localise the damage (flood, fire, theft, unclear)."""
    if not text:
        return None
    up = " " + re.sub(r"\s+", " ", text.upper()) + " "
    zones: set[str] = set()
    for zone, words in NARRATIVE_ZONES:
        if any(w in up for w in words):
            zones.add(zone)
    # "ditabrak dari belakang" contains "TABRAK" but must not imply a front impact on our vehicle
    if "REAR" in zones and "FRONT" in zones and not re.search(r"\b(MENABRAK|MENUBRUK|NABRAK|CRASHED INTO|HEAD-ON)\b", up):
        zones.discard("FRONT")
    if not zones and any(w in up for w in NON_LOCALIZED):
        return None
    if "SIDE" in zones:
        zones.discard("SIDE")
        zones |= {"LEFT", "RIGHT"}
    return zones or None


def observed_zones(parts: list[str]) -> set[str]:
    return {z for z in (part_zone(p) for p in parts) if z and z != "ANY"}


def narrative_match(narrative: str | None, damaged_parts: list[str]) -> tuple[bool | None, set[str] | None, set[str]]:
    expected = narrative_zones(narrative)
    observed = observed_zones(damaged_parts)
    if expected is None or not observed:
        return None, expected, observed
    # corners: a front-left corner hit legitimately shows FRONT and LEFT damage
    return bool(expected & observed), expected, observed


def photographed_zones(viewpoints: list[str | None]) -> set[str]:
    zones: set[str] = set()
    for vp in viewpoints:
        zones |= VIEWPOINT_ZONES.get(vp or "", set())
    return zones


def unverified_estimate_lines(items: list[dict[str, Any]], damaged_parts: set[str], photographed: set[str]) -> list[dict[str, Any]]:
    """Billed parts with no visible damage although their area was photographed (CL-FR-36).

    Labour/paint lines for the same part are covered by the part itself. Hidden parts (radiator, reinforcement)
    are only questioned when nothing in their zone is damaged."""
    damaged_zones = observed_zones(list(damaged_parts))
    out = []
    for item in items:
        part = item.get("part") or part_from_text(item.get("description", ""))
        if not part:
            continue
        zone = part_zone(part)
        if part in damaged_parts:
            continue
        if is_hidden(part):
            if zone in damaged_zones or not damaged_zones:
                continue
        elif zone not in photographed and zone != "ANY":
            continue  # we cannot judge a part that no photo shows
        out.append({"line": item.get("line"), "part": part, "description": item.get("description"),
                    "total": item.get("total"), "page_id": item.get("page_id"), "bbox": item.get("bbox")})
    return out


def same_vehicle(photo_facts: list[dict[str, Any]]) -> tuple[bool | None, str]:
    """photo_facts: [{"plate": str|None, "color": str|None, "slot": str|None}] for vehicle photos.

    Different readable plates, or dominant colours that are not neighbours, indicate different vehicles."""
    plates = sorted({plate_key(p["plate"]) for p in photo_facts if p.get("plate") and plate_key(p["plate"])})
    clusters: list[str] = []
    for key in plates:  # one-character differences are OCR slips (C/O/Q, 8/B), not different vehicles
        if not any(plates_similar(key, c) for c in clusters):
            clusters.append(key)
    if len(clusters) > 1:
        return False, "plates " + ", ".join(clusters)
    colors = [p["color"] for p in photo_facts if p.get("color") and p.get("slot") not in ("ODOMETER", "CHASSIS", "PLATE")]
    if len(colors) >= 2:
        common, count = Counter(colors).most_common(1)[0]
        outliers = [c for c in colors if c != common and c not in COLOR_NEIGHBOURS.get(common, set())]
        if outliers and count >= 2 and len(outliers) >= 1 and len(outliers) / len(colors) >= 0.34:
            return False, f"colours {common} vs {', '.join(sorted(set(outliers)))}"
    if plates or len(colors) >= 2:
        return True, ""
    return None, ""


def dominant_photo_color(photo_facts: list[dict[str, Any]]) -> str | None:
    colors = [p["color"] for p in photo_facts if p.get("color") and p.get("slot") not in ("ODOMETER", "CHASSIS", "PLATE")]
    return Counter(colors).most_common(1)[0][0] if colors else None
