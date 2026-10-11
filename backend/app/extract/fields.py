"""Normalise and validate extracted values per field kind (CL-FR-22)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.normalize.dates import is_lifetime, parse_date, parse_time
from app.normalize.money import parse_idr
from app.normalize.names import normalize_name
from app.normalize.nik import clean_nik, parse_nik
from app.normalize.plates import parse_plate
from app.normalize.text import clean_ws
from app.normalize.vehicle import canonical_color, chassis_format, normalize_chassis, normalize_engine

SIM_CLASSES = ["A UMUM", "B1 UMUM", "B2 UMUM", "CII", "CI", "B1", "B2", "DI", "A", "C", "D"]
BANKS = {
    "BCA": ["BANK CENTRAL ASIA", "BCA"], "BRI": ["BANK RAKYAT INDONESIA", "BRI"], "BNI": ["BANK NEGARA INDONESIA", "BNI"],
    "MANDIRI": ["MANDIRI"], "BSI": ["BANK SYARIAH INDONESIA", "BSI"], "BTN": ["BANK TABUNGAN NEGARA", "BTN"],
    "CIMB NIAGA": ["CIMB"], "DANAMON": ["DANAMON"], "PERMATA": ["PERMATA"], "OCBC": ["OCBC"], "PANIN": ["PANIN"],
    "MAYBANK": ["MAYBANK"], "BJB": ["BJB", "BANK JABAR"], "MEGA": ["BANK MEGA"], "BTPN": ["BTPN", "JENIUS"], "JAGO": ["BANK JAGO"],
}
EXTENSION_KEYWORDS = {
    "FLOOD": ["BANJIR", "FLOOD", "ANGIN TOPAN", "TOPAN", "TYPHOON", "BADAI", "HUJAN ES", "TANAH LONGSOR"],
    "RSMDCC": ["HURU-HARA", "HURU HARA", "KERUSUHAN", "RSMDCC", "SRCC", "RIOT", "PEMOGOKAN"],
    "EQVET": ["GEMPA", "EARTHQUAKE", "EQVET", "TSUNAMI", "LETUSAN GUNUNG", "VOLCANIC"],
    "TS": ["TERORISME", "TERRORISM", "SABOTASE", "SABOTAGE"],
    "TPL": ["TANGGUNG JAWAB HUKUM", "TJH", "THIRD PARTY LIABILITY", "PIHAK KETIGA", "TPL"],
    "PA_DRIVER": ["KECELAKAAN DIRI PENGEMUDI", "PA DRIVER", "PA PENGEMUDI"],
    "PA_PASSENGER": ["KECELAKAAN DIRI PENUMPANG", "PA PASSENGER", "PA PENUMPANG"],
    "AUTHORIZED_WORKSHOP": ["BENGKEL RESMI", "AUTHORIZED WORKSHOP", "BENGKEL AUTHORIZED"],
}
_NEGATION = re.compile(r"\b(TIDAK|TANPA|KECUALI|EXCLUDING|EXCLUDED|NOT|EXCEPT)\b")


@dataclass
class Normalized:
    value: Any
    valid: bool
    codes: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)


def parse_extensions(text: str | None) -> list[str]:
    if not text:
        return []
    found: list[str] = []
    for chunk in re.split(r"[,;\n/]|\bDAN\b|\bAND\b|\+", str(text).upper()):
        if _NEGATION.search(chunk):
            continue
        for ext, words in EXTENSION_KEYWORDS.items():
            if ext not in found and any(re.search(rf"(?<![A-Z]){re.escape(w)}(?![A-Z])", chunk) for w in words):
                found.append(ext)
    return found


def parse_coverage_type(text: str | None) -> str | None:
    if not text:
        return None
    up = str(text).upper()
    if any(k in up for k in ("TOTAL LOSS ONLY", "TLO", "KERUGIAN TOTAL")):
        return "TLO"
    if any(k in up for k in ("COMPREHENSIVE", "KOMPREHENSIF", "ALL RISK", "GABUNGAN", "KOMBINASI")):
        return "COMPREHENSIVE"
    return None


def parse_sim_class(text: str | None) -> str | None:
    if not text:
        return None
    up = re.sub(r"\s+", " ", str(text).upper().replace("SIM", " ")).strip()
    up = up.replace("Ⅱ", "II").replace("C 1", "CI").replace("C 2", "CII").replace("C1", "CI").replace("C2", "CII")
    for cls in SIM_CLASSES:
        if re.search(rf"(?<![A-Z0-9]){re.escape(cls)}(?![A-Z0-9])", up):
            return cls
    return None


def parse_gender(text: str | None) -> str | None:
    if not text:
        return None
    up = str(text).upper().strip()
    if up.startswith(("PEREMPUAN", "WANITA", "FEMALE")):
        return "F"
    if up.startswith(("LAKI", "PRIA", "MALE")):
        return "M"
    return None


def parse_bank(text: str | None) -> str | None:
    if not text:
        return None
    up = str(text).upper()
    for canon, words in BANKS.items():
        if any(re.search(rf"(?<![A-Z]){re.escape(w)}(?![A-Z])", up) for w in words):
            return canon
    return None


def normalize_phone(text: str | None) -> str | None:
    digits = re.sub(r"\D", "", str(text or ""))
    if digits.startswith("62"):
        digits = "0" + digits[2:]
    if digits.startswith("8"):
        digits = "0" + digits
    return digits if 9 <= len(digits) <= 14 and digits.startswith("0") else None


def normalize_value(kind: str, raw: Any, today: date | None = None) -> Normalized:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return Normalized(None, False, ["EMPTY"])
    text = clean_ws(str(raw)) if not isinstance(raw, (list, dict)) else raw
    if kind == "nik":
        info = parse_nik(text, today)
        return Normalized(info.nik or clean_nik(text), info.valid, [] if info.valid else ["NIK_INVALID"],
                          {"errors": info.errors, "nik_birth_date": info.birth_date.isoformat() if info.birth_date else None, "nik_gender": info.gender})
    if kind in ("date", "birth_date"):
        d = parse_date(text, birth=kind == "birth_date", today=today)
        return Normalized(d.isoformat() if d else None, d is not None, [] if d else ["DATE_INVALID"])
    if kind == "date_or_lifetime":
        if is_lifetime(text):
            return Normalized("LIFETIME", True)
        d = parse_date(text, today=today)
        return Normalized(d.isoformat() if d else None, d is not None, [] if d else ["DATE_INVALID"])
    if kind == "time":
        t = parse_time(text)
        return Normalized(t, t is not None, [] if t else ["TIME_INVALID"])
    if kind == "money":
        amount = parse_idr(text)
        return Normalized(amount, amount is not None, [] if amount is not None else ["AMOUNT_INVALID"])
    if kind == "plate":
        plate = parse_plate(text)
        if not plate:
            return Normalized(text.upper(), False, ["PLATE_INVALID_FORMAT"])
        return Normalized(plate.display, True, [] if plate.known_prefix else ["PLATE_UNKNOWN_PREFIX"], {"ocr_substitutions": plate.substitutions})
    if kind == "chassis":
        value = normalize_chassis(text)
        fmt = chassis_format(text)
        return Normalized(value, fmt != "INVALID", [] if fmt == "VIN" else (["CHASSIS_INVALID_FORMAT"]), {"format": fmt})
    if kind == "engine":
        value = normalize_engine(text)
        return Normalized(value, bool(value) and len(value) >= 5, [] if value and len(value) >= 5 else ["ENGINE_INVALID"])
    if kind == "year":
        m = re.search(r"(19[5-9]\d|20\d{2})", text)
        year = int(m.group(1)) if m else None
        ok = year is not None and year <= (today or date.today()).year + 1
        return Normalized(year if ok else None, ok, [] if ok else ["YEAR_INVALID"])
    if kind == "cc":
        m = re.search(r"(\d[\d.]{1,6})", text)
        cc = int(m.group(1).replace(".", "")) if m else None
        ok = cc is not None and 50 <= cc <= 16000
        return Normalized(cc if ok else None, ok, [] if ok else ["CC_INVALID"])
    if kind == "color":
        return Normalized(text.upper(), True, [], {"canonical": canonical_color(text)})
    if kind == "sim_class":
        cls = parse_sim_class(text)
        return Normalized(cls, cls is not None, [] if cls else ["SIM_CLASS_INVALID"])
    if kind == "sim_number":
        digits = re.sub(r"\D", "", text)
        ok = 12 <= len(digits) <= 16
        return Normalized(digits or None, ok, [] if ok else ["SIM_NUMBER_INVALID"])
    if kind == "gender":
        g = parse_gender(text)
        return Normalized(g, g is not None, [] if g else ["GENDER_INVALID"])
    if kind == "coverage_type":
        c = parse_coverage_type(text)
        return Normalized(c, c is not None, [] if c else ["COVERAGE_UNKNOWN"])
    if kind == "extensions":
        values = raw if isinstance(raw, list) else parse_extensions(text)
        return Normalized(values, True)
    if kind == "policy_number":
        value = re.sub(r"\s+", "", str(text).upper()).strip(".:")
        ok = bool(re.fullmatch(r"[A-Z0-9][A-Z0-9./\-]{4,40}", value))
        return Normalized(value, ok, [] if ok else ["POLICY_NUMBER_INVALID"])
    if kind == "phone":
        p = normalize_phone(text)
        return Normalized(p, p is not None, [] if p else ["PHONE_INVALID"])
    if kind == "account_number":
        digits = re.sub(r"\D", "", text)
        ok = 6 <= len(digits) <= 20
        return Normalized(digits or None, ok, [] if ok else ["ACCOUNT_INVALID"])
    if kind == "bank_name":
        b = parse_bank(text)
        return Normalized(b or text.upper(), b is not None, [] if b else ["BANK_UNKNOWN"])
    if kind == "name":
        name = re.sub(r"[^A-Za-z.,'\- ]", " ", text).strip(" .,-")
        name = clean_ws(name).upper()
        ok = len(normalize_name(name)) >= 2
        return Normalized(name or None, ok, [] if ok else ["NAME_INVALID"])
    if kind == "line_items":
        items = raw if isinstance(raw, list) else []
        return Normalized(items, bool(items), [] if items else ["NO_LINE_ITEMS"])
    return Normalized(text, True)
