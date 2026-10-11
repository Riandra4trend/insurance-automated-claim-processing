"""Person / company name normalisation and fuzzy matching (RapidFuzz)."""
from __future__ import annotations

import re
import unicodedata

from rapidfuzz import fuzz

TITLES = {
    "H", "HJ", "HAJI", "HAJJAH", "HAJAH", "IR", "DR", "DRS", "DRA", "PROF", "SE", "ST", "SH", "SKOM", "SPD", "SS",
    "SSOS", "SIP", "SKED", "SPSI", "SAK", "MM", "MSC", "MBA", "MT", "MSI", "MH", "MPD", "AMD", "BSC", "BA", "SPOG",
    "BAPAK", "BPK", "PAK", "IBU", "BU", "SDR", "SDRI", "TN", "NY", "NN", "ALM", "ALMH", "MR", "MRS", "MS", "MISS",
}
COMPANY_MARKERS = {"PT", "CV", "TBK", "UD", "PD", "KOPERASI", "YAYASAN", "FIRMA", "PERSERO", "PERUM"}
CANONICAL = {
    "MUHAMMAD": {"MUHAMAD", "MUHAMMAD", "MOHAMMAD", "MOHAMAD", "MOHAMMED", "MUHAMMED", "MOCH", "MOCHAMAD",
                 "MOCHAMMAD", "MOH", "MUH", "MHD", "MOHD", "MUHD"},
    "ABDUL": {"ABD", "ABDOEL"},
    "NUR": {"NOER", "NOOR", "NURUL"},
    "SITI": {"SITTI"},
}
_CANON_LOOKUP = {variant: canon for canon, variants in CANONICAL.items() for variant in variants}


def _strip_accents(s: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))


def name_tokens(name: str | None) -> list[str]:
    if not name:
        return []
    s = _strip_accents(str(name)).upper()
    # remove degree suffixes written with dots/commas first, e.g. "BUDI, S.E., M.M."
    s = re.sub(r"\b([A-Z])\.([A-Z]{1,4})\.?(?=[\s,]|$)", r"\1\2", s)
    s = re.sub(r"[^A-Z\s]", " ", s)
    out = []
    for tok in s.split():
        if tok in TITLES:
            continue
        out.append(_CANON_LOOKUP.get(tok, tok))
    return out


def normalize_name(name: str | None) -> str:
    return " ".join(name_tokens(name))


def is_company(name: str | None) -> bool:
    if not name:
        return False
    toks = set(re.sub(r"[^A-Z\s]", " ", str(name).upper()).split())
    return bool(toks & COMPANY_MARKERS)


def name_similarity(a: str | None, b: str | None) -> int | None:
    """0..100; None when either side is missing. Tolerates titles, word order, initials and spelling variants."""
    ta, tb = name_tokens(a), name_tokens(b)
    if not ta or not tb:
        return None
    na, nb = " ".join(ta), " ".join(tb)
    if na == nb:
        return 100
    score = max(fuzz.token_sort_ratio(na, nb), fuzz.token_set_ratio(na, nb) - 5)
    shorter, longer = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    matched = 0
    for tok in shorter:
        for other in longer:
            if tok == other or (len(tok) == 1 and other.startswith(tok)) or (len(other) == 1 and tok.startswith(other)):
                matched += 1
                break
            if len(tok) > 3 and len(other) > 3 and fuzz.ratio(tok, other) >= 85:
                matched += 1
                break
    if matched == len(shorter) and len(shorter) >= 2:
        score = max(score, 92)
    elif matched == len(shorter) == 1 and len(longer) <= 2 and len(shorter[0]) > 2:
        score = max(score, 80)
    return int(round(score))


def name_match_level(score: int | None) -> str | None:
    if score is None:
        return None
    if score >= 85:
        return "MATCH"
    if score >= 70:
        return "PARTIAL"
    return "MISMATCH"
