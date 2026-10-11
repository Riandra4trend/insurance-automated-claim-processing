"""Chassis (VIN / nomor rangka), engine numbers, colours and vehicle descriptors."""
from __future__ import annotations

import re

from rapidfuzz.distance import Levenshtein

_VIN_FIX = str.maketrans({"I": "1", "O": "0", "Q": "0"})
_VIN_CHARS = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")


def normalize_chassis(text: str | None) -> str | None:
    if not text:
        return None
    s = re.sub(r"[^A-Z0-9]", "", str(text).upper())
    if not s:
        return None
    if len(s) == 17:
        s = s.translate(_VIN_FIX)  # I, O, Q never appear in a 17-character VIN
    return s


def chassis_format(text: str | None) -> str:
    """'VIN' (17 valid chars), 'NON_STANDARD' (older / imported formats) or 'INVALID'."""
    s = normalize_chassis(text)
    if not s:
        return "INVALID"
    if _VIN_CHARS.match(s):
        return "VIN"
    if 6 <= len(s) <= 20:
        return "NON_STANDARD"
    return "INVALID"


def chassis_match(a: str | None, b: str | None) -> str | None:
    """'MATCH', 'NEAR' (one edit - usually an OCR error), 'MISMATCH' or None when unknown."""
    na, nb = normalize_chassis(a), normalize_chassis(b)
    if not na or not nb:
        return None
    if na == nb:
        return "MATCH"
    if Levenshtein.distance(na, nb) <= 1:
        return "NEAR"
    return "MISMATCH"


def normalize_engine(text: str | None) -> str | None:
    if not text:
        return None
    s = re.sub(r"[^A-Z0-9]", "", str(text).upper())
    return s or None


COLORS = {
    "BLACK": ["HITAM", "BLACK", "HITAM METALIK"],
    "WHITE": ["PUTIH", "WHITE", "PUTIH MUTIARA"],
    "SILVER": ["SILVER", "PERAK", "SILVER METALIK", "ABU-ABU METALIK"],
    "GRAY": ["ABU-ABU", "ABU ABU", "ABU", "GREY", "GRAY", "ABU ABU METALIK"],
    "RED": ["MERAH", "RED", "MAROON", "MARUN"],
    "BLUE": ["BIRU", "BLUE", "BIRU TUA", "NAVY"],
    "GREEN": ["HIJAU", "GREEN"],
    "YELLOW": ["KUNING", "YELLOW"],
    "BROWN": ["COKLAT", "COKELAT", "BROWN", "BRONZE"],
    "ORANGE": ["ORANYE", "ORANGE", "JINGGA"],
}
# Colours that a camera can legitimately confuse.
COLOR_NEIGHBOURS = {
    "SILVER": {"GRAY", "WHITE"},
    "GRAY": {"SILVER", "BLACK"},
    "WHITE": {"SILVER"},
    "BLACK": {"GRAY", "BLUE"},
    "BROWN": {"ORANGE", "RED"},
    "RED": {"ORANGE", "BROWN"},
    "BLUE": {"BLACK", "GRAY"},
}


def canonical_color(text: str | None) -> str | None:
    if not text:
        return None
    s = re.sub(r"\s+", " ", str(text).upper().replace("/", " ")).strip()
    best = None
    for canon, names in COLORS.items():
        for name in names:
            if s == name or s.startswith(name + " ") or (" " + name) in (" " + s):
                if best is None or len(name) > best[1]:
                    best = (canon, len(name))
    return best[0] if best else None


def colors_compatible(a: str | None, b: str | None) -> bool | None:
    ca, cb = canonical_color(a) or (a if a in COLORS else None), canonical_color(b) or (b if b in COLORS else None)
    if not ca or not cb:
        return None
    return ca == cb or cb in COLOR_NEIGHBOURS.get(ca, set())


def vehicle_category(jenis: str | None, model: str | None = None) -> str:
    s = f"{jenis or ''} {model or ''}".upper()
    if any(k in s for k in ("SEPEDA MOTOR", "SPM", "SOLO", "SCOOTER", "SKUTER", "MOTOR CYCLE", "MOTORCYCLE")):
        return "MOTORCYCLE"
    if any(k in s for k in ("TRUK", "TRUCK", "TRONTON", "DUMP")):
        return "TRUCK"
    if "BUS" in s.split() or "MICROBUS" in s or "MIKROBUS" in s:
        return "BUS"
    if any(k in s for k in ("PICK UP", "PICKUP", "PICK-UP", "BAK TERBUKA")):
        return "PICKUP"
    return "CAR"
