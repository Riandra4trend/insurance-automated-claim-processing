"""Parse Indonesian amounts written in words ("terbilang"), e.g. on a kwitansi:
"delapan belas juta lima ratus ribu rupiah" -> 18_500_000. Tolerates OCR spelling noise."""
from __future__ import annotations

import re

from rapidfuzz import process

UNITS = {
    "nol": 0, "satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5, "enam": 6, "tujuh": 7, "delapan": 8,
    "sembilan": 9,
}
SPECIAL = {"sepuluh": 10, "sebelas": 11, "seratus": 100}
SCALES = {"ribu": 10**3, "juta": 10**6, "miliar": 10**9, "milyar": 10**9, "triliun": 10**12}
GROUP_WORDS = {"belas", "puluh", "ratus"}
IGNORE = {"rupiah", "rp", "terbilang", "dan", "koma", "nol", "sen", "saja", "only", "say"}
VOCAB = list(UNITS) + list(SPECIAL) + list(SCALES) + list(GROUP_WORDS) + ["seribu", "sejuta", "semiliar"]


def _tokens(text: str) -> list[str]:
    s = re.sub(r"[^a-z\s]", " ", text.lower())
    out: list[str] = []
    for raw in s.split():
        if raw in IGNORE:
            continue
        tok = raw
        if tok not in VOCAB:
            match = process.extractOne(tok, VOCAB, score_cutoff=80)
            if not match:
                continue
            tok = match[0]
        out.append(tok)
    return out


def parse_terbilang(text: str | None) -> int | None:
    if not text:
        return None
    tokens = _tokens(text)
    if not tokens:
        return None
    total = 0
    group = 0
    unit = 0
    seen_number = False
    for tok in tokens:
        if tok in UNITS:
            unit += UNITS[tok]
            seen_number = True
        elif tok in SPECIAL:
            group += SPECIAL[tok]
            seen_number = True
        elif tok == "belas":
            group += unit + 10
            unit = 0
        elif tok == "puluh":
            group += unit * 10
            unit = 0
        elif tok == "ratus":
            group += unit * 100
            unit = 0
        elif tok in ("seribu", "sejuta", "semiliar"):
            scale = {"seribu": 10**3, "sejuta": 10**6, "semiliar": 10**9}[tok]
            total += (group + unit or 1) * scale
            group = unit = 0
            seen_number = True
        elif tok in SCALES:
            total += (group + unit) * SCALES[tok]
            group = unit = 0
    total += group + unit
    return total if seen_number else None
