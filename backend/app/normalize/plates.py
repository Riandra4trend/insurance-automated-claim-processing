"""Indonesian licence plate normalisation ("B 1234 XYZ") with OCR confusion repair."""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass

# Region prefixes (Korlantas). Unknown prefixes are accepted with a lower score (new codes appear over time).
KNOWN_PREFIXES = {
    "A", "B", "D", "E", "F", "G", "H", "K", "L", "M", "N", "P", "R", "S", "T", "W", "Z",
    "AA", "AB", "AD", "AE", "AG", "BA", "BB", "BD", "BE", "BG", "BH", "BK", "BL", "BM", "BN", "BP",
    "DA", "DB", "DC", "DD", "DE", "DG", "DH", "DK", "DL", "DM", "DN", "DP", "DR", "DS", "DT", "DW",
    "EA", "EB", "ED", "KB", "KH", "KT", "KU", "PA", "PB", "PG", "PS", "PT", "PY",
}
_TO_DIGIT = {"O": "0", "D": "0", "Q": "0", "I": "1", "L": "1", "J": "1", "Z": "2", "S": "5", "B": "8", "G": "6", "T": "7", "A": "4"}
_TO_LETTER = {"0": "O", "1": "I", "2": "Z", "5": "S", "8": "B", "6": "G", "7": "T", "4": "A"}
_TRAILING_EXPIRY = re.compile(r"\s+\d{2}\s*[.\-/]\s*\d{2}\s*$")


@dataclass(frozen=True)
class Plate:
    prefix: str
    number: str
    suffix: str
    substitutions: int
    known_prefix: bool

    @property
    def display(self) -> str:
        return " ".join(p for p in (self.prefix, self.number, self.suffix) if p)

    @property
    def key(self) -> str:
        return f"{self.prefix}{self.number}{self.suffix}"


def _as_letters(seg: str) -> tuple[str, int] | None:
    out, subs = [], 0
    for ch in seg:
        if ch.isalpha():
            out.append(ch)
        elif ch in _TO_LETTER:
            out.append(_TO_LETTER[ch])
            subs += 1
        else:
            return None
    return "".join(out), subs


def _as_digits(seg: str) -> tuple[str, int] | None:
    out, subs = [], 0
    for ch in seg:
        if ch.isdigit():
            out.append(ch)
        elif ch in _TO_DIGIT:
            out.append(_TO_DIGIT[ch])
            subs += 1
        else:
            return None
    return "".join(out), subs


def _build(prefix: str, number: str, suffix: str) -> Plate | None:
    p = _as_letters(prefix)
    n = _as_digits(number)
    s = _as_letters(suffix) if suffix else ("", 0)
    if not p or not n or s is None:
        return None
    if not (1 <= len(p[0]) <= 2 and 1 <= len(n[0]) <= 4 and len(s[0]) <= 3):
        return None
    if n[0].startswith("0") or n[1] >= len(n[0]):  # the number needs at least one genuine digit
        return None
    subs = p[1] + n[1] + s[1]
    if subs > 2:
        return None
    return Plate(p[0], n[0], s[0], subs, p[0] in KNOWN_PREFIXES)


def parse_plate(text: str | None) -> Plate | None:
    if not text:
        return None
    s = _TRAILING_EXPIRY.sub("", re.sub(r"\s+", " ", str(text).upper()).strip())  # plate expiry stamp "09.27"
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if not s:
        return None
    candidates: list[Plate] = []
    tokens = s.split(" ")
    if 2 <= len(tokens) <= 3:
        pl = _build(tokens[0], tokens[1], tokens[2] if len(tokens) == 3 else "")
        if pl:
            candidates.append(pl)
    compact = s.replace(" ", "")
    if 2 <= len(compact) <= 9:
        for p_len, n_len in itertools.product((1, 2), (1, 2, 3, 4)):
            if p_len + n_len > len(compact) or len(compact) - p_len - n_len > 3:
                continue
            pl = _build(compact[:p_len], compact[p_len : p_len + n_len], compact[p_len + n_len :])
            if pl:
                candidates.append(pl)
    if not candidates:
        return None
    # Prefer known prefixes, then fewest OCR substitutions, then longest number (plates usually have 4 digits).
    candidates.sort(key=lambda p: (not p.known_prefix, p.substitutions, -len(p.number)))
    return candidates[0]


def normalize_plate(text: str | None) -> str | None:
    plate = parse_plate(text)
    return plate.display if plate else None


def plate_key(text: str | None) -> str | None:
    plate = parse_plate(text)
    return plate.key if plate else None


def plates_match(a: str | None, b: str | None) -> bool | None:
    """True/False when both readable, None when either side is missing/unreadable."""
    ka, kb = plate_key(a), plate_key(b)
    if not ka or not kb:
        return None
    return ka == kb


def plates_similar(a: str | None, b: str | None, max_edits: int = 1) -> bool | None:
    """Same plate allowing one OCR slip (C/O/Q, 8/B ...). None when either side is unreadable."""
    from rapidfuzz.distance import Levenshtein

    ka, kb = plate_key(a), plate_key(b)
    if not ka or not kb:
        return None
    return Levenshtein.distance(ka, kb) <= max_edits
