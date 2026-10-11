"""NIK (Nomor Induk Kependudukan) structure validation.

16 digits: PP KK CC DDMMYY SSSS — province, regency/city, district, birth date (day + 40 for women), serial.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

PROVINCE_CODES = {
    "11": "ACEH", "12": "SUMATERA UTARA", "13": "SUMATERA BARAT", "14": "RIAU", "15": "JAMBI",
    "16": "SUMATERA SELATAN", "17": "BENGKULU", "18": "LAMPUNG", "19": "KEPULAUAN BANGKA BELITUNG",
    "21": "KEPULAUAN RIAU", "31": "DKI JAKARTA", "32": "JAWA BARAT", "33": "JAWA TENGAH",
    "34": "DI YOGYAKARTA", "35": "JAWA TIMUR", "36": "BANTEN", "51": "BALI", "52": "NUSA TENGGARA BARAT",
    "53": "NUSA TENGGARA TIMUR", "61": "KALIMANTAN BARAT", "62": "KALIMANTAN TENGAH",
    "63": "KALIMANTAN SELATAN", "64": "KALIMANTAN TIMUR", "65": "KALIMANTAN UTARA", "71": "SULAWESI UTARA",
    "72": "SULAWESI TENGAH", "73": "SULAWESI SELATAN", "74": "SULAWESI TENGGARA", "75": "GORONTALO",
    "76": "SULAWESI BARAT", "81": "MALUKU", "82": "MALUKU UTARA", "91": "PAPUA BARAT / PAPUA",
    "92": "PAPUA BARAT", "93": "PAPUA SELATAN", "94": "PAPUA / PAPUA TENGAH", "95": "PAPUA PEGUNUNGAN",
    "96": "PAPUA BARAT DAYA",
}
_OCR_FIX = str.maketrans({"O": "0", "o": "0", "D": "0", "I": "1", "l": "1", "|": "1", "S": "5", "B": "8", "Z": "2", "?": "7"})


@dataclass
class NikInfo:
    nik: str
    valid: bool
    errors: list[str] = field(default_factory=list)
    province: str | None = None
    birth_date: date | None = None
    gender: str | None = None  # "M" | "F"


def clean_nik(text: str | None) -> str | None:
    if not text:
        return None
    s = str(text).strip().translate(_OCR_FIX)
    digits = "".join(ch for ch in s if ch.isdigit())
    return digits or None


def parse_nik(text: str | None, today: date | None = None) -> NikInfo:
    nik = clean_nik(text) or ""
    info = NikInfo(nik=nik, valid=False)
    if len(nik) != 16:
        info.errors.append("LENGTH")
        return info
    prov, reg, dist = nik[0:2], nik[2:4], nik[4:6]
    dd, mm, yy, serial = int(nik[6:8]), int(nik[8:10]), int(nik[10:12]), nik[12:16]
    if prov not in PROVINCE_CODES:
        info.errors.append("PROVINCE")
    else:
        info.province = PROVINCE_CODES[prov]
    if reg == "00":
        info.errors.append("REGENCY")
    if dist == "00":
        info.errors.append("DISTRICT")
    gender = "F" if dd > 40 else "M"
    day = dd - 40 if dd > 40 else dd
    today = today or date.today()
    # KTP holders are at least 17: a 20xx reading that makes the holder younger than 17 must be 19xx.
    year = 2000 + yy if 2000 + yy <= today.year - 17 else 1900 + yy
    try:
        info.birth_date = date(year, mm, day)
        info.gender = gender
    except ValueError:
        info.errors.append("BIRTH_DATE")
    if serial == "0000":
        info.errors.append("SERIAL")
    info.valid = not info.errors
    return info


def compare_nik_birthdate(info: NikInfo, birth_date: date | None) -> bool | None:
    """True when the birth date encoded in the NIK matches the printed birth date (day, month and 2-digit year)."""
    if not info.birth_date or not birth_date:
        return None
    return (
        info.birth_date.day == birth_date.day
        and info.birth_date.month == birth_date.month
        and info.birth_date.year % 100 == birth_date.year % 100
    )


def compare_nik_gender(info: NikInfo, gender_text: str | None) -> bool | None:
    if not info.gender or not gender_text:
        return None
    g = gender_text.strip().upper()
    printed = "F" if g.startswith(("PEREMPUAN", "WANITA", "FEMALE", "P")) else "M" if g.startswith(("LAKI", "PRIA", "MALE", "L")) else None
    if printed is None:
        return None
    return printed == info.gender
