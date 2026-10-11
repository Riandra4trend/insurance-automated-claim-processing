"""Generic text helpers: whitespace, addresses, location similarity, working days."""
from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta

from rapidfuzz import fuzz

_ADDRESS_ABBREV = [
    (r"\bJALAN\b", "JL"), (r"\bJLN\b", "JL"), (r"\bGANG\b", "GG"), (r"\bNOMOR\b", "NO"), (r"\bNOMER\b", "NO"),
    (r"\bKELURAHAN\b", "KEL"), (r"\bKECAMATAN\b", "KEC"), (r"\bKABUPATEN\b", "KAB"), (r"\bKOTA ADM\w*\b", "KOTA"),
    (r"\bPERUMAHAN\b", "PERUM"), (r"\bKOMPLEK\b", "KOMP"), (r"\bKOMPLEKS\b", "KOMP"), (r"\bBLOK\b", "BLK"),
    (r"\bRUKUN TETANGGA\b", "RT"), (r"\bRUKUN WARGA\b", "RW"), (r"\bRAYA\b", "RAYA"),
]


def clean_ws(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def ascii_upper(text: str | None) -> str:
    s = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in s if not unicodedata.combining(ch)).upper()


def normalize_address(text: str | None) -> str:
    s = ascii_upper(text)
    s = re.sub(r"[^A-Z0-9/\s]", " ", s)
    for pattern, repl in _ADDRESS_ABBREV:
        s = re.sub(pattern, repl, s)
    return clean_ws(s)


def location_similarity(a: str | None, b: str | None) -> int | None:
    if not a or not b:
        return None
    na, nb = normalize_address(a), normalize_address(b)
    if not na or not nb:
        return None
    return int(round(max(fuzz.token_set_ratio(na, nb), fuzz.partial_ratio(na, nb) - 10)))


def working_days_between(start: date, end: date, holidays: set[date] | None = None) -> int:
    """Number of working days after `start` up to and including `end` (0 if end <= start)."""
    if end <= start:
        return 0
    holidays = holidays or set()
    days = 0
    d = start
    while d < end:
        d += timedelta(days=1)
        if d.weekday() < 5 and d not in holidays:
            days += 1
    return days
