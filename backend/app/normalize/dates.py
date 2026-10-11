"""Date and time parsing for Indonesian and English documents.

Handles: 28-09-2026, 28/09/26, 28.09.2026, 2026-09-28, "28 September 2026", "28 SEPT 2026", "28-Agu-2026",
"Senin, 28 September 2026", "September 28, 2026", OCR confusions in digits (O->0, I/l->1), "SEUMUR HIDUP".
Indonesian documents are day-first; month-first is only used when the day-first reading is impossible.
"""
from __future__ import annotations

import re
from datetime import date, datetime

MONTHS: dict[str, int] = {
    "januari": 1, "january": 1, "jan": 1,
    "februari": 2, "pebruari": 2, "february": 2, "feb": 2, "peb": 2,
    "maret": 3, "march": 3, "mar": 3, "mrt": 3,
    "april": 4, "apr": 4,
    "mei": 5, "may": 5,
    "juni": 6, "june": 6, "jun": 6,
    "juli": 7, "july": 7, "jul": 7,
    "agustus": 8, "august": 8, "agu": 8, "agt": 8, "ags": 8, "agst": 8, "aug": 8,
    "september": 9, "sept": 9, "sep": 9,
    "oktober": 10, "october": 10, "okt": 10, "oct": 10,
    "november": 11, "nopember": 11, "nov": 11, "nop": 11,
    "desember": 12, "december": 12, "des": 12, "dec": 12,
}
WEEKDAYS = r"(senin|selasa|rabu|kamis|jumat|jum'at|sabtu|minggu|monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
LIFETIME = {"SEUMUR HIDUP", "SEUMUR-HIDUP", "LIFETIME"}

_OCR_DIGIT_FIX = str.maketrans({"O": "0", "o": "0", "D": "0", "I": "1", "l": "1", "|": "1", "S": "5", "B": "8", "Z": "2"})
_NUMERIC = re.compile(r"(?<!\d)(\d{1,4})\s*[-/.\s]\s*(\d{1,2})\s*[-/.\s]\s*(\d{2,4})(?!\d)")
_TEXTUAL_DMY = re.compile(r"(?<!\d)(\d{1,2})\s*[-/.\s]?\s*([A-Za-z]{3,10})\.?\s*[-/.,\s]?\s*(\d{2,4})(?!\d)")
_TEXTUAL_MDY = re.compile(r"([A-Za-z]{3,10})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})")


def _year(y: int, *, birth: bool = False, today: date | None = None) -> int:
    if y >= 100:
        return y
    today = today or date.today()
    if birth:  # birth dates are in the past; adults
        return 2000 + y if 2000 + y <= today.year else 1900 + y
    # event dates: assume within (today.year - 79 .. today.year + 20)
    return 2000 + y if 2000 + y <= today.year + 20 else 1900 + y


def _make(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _fix_digits(text: str) -> str:
    # Repair OCR letter/digit confusions only inside tokens that look numeric overall (e.g. "28-O9-2O26").
    def fix(token: str) -> str:
        digits = sum(ch.isdigit() for ch in token)
        return token.translate(_OCR_DIGIT_FIX) if digits and digits >= len(token) * 0.5 else token

    return re.sub(
        r"(?<![A-Za-z0-9])[0-9OolIDSBZ|]+(?:[-/.][0-9OolIDSBZ|]+)+(?![A-Za-z0-9])", lambda m: fix(m.group(0)), text
    )


def is_lifetime(text: str | None) -> bool:
    return bool(text) and text.strip().upper().replace("  ", " ") in LIFETIME


def parse_date(text: str | None, *, birth: bool = False, today: date | None = None) -> date | None:
    if not text:
        return None
    raw = str(text).strip()
    if not raw or is_lifetime(raw):
        return None
    s = re.sub(rf"^\s*{WEEKDAYS}\s*,?\s*", "", raw, flags=re.IGNORECASE)
    s = _fix_digits(s)

    # 1) textual month: 28 September 2026 / 28-Sep-26
    m = _TEXTUAL_DMY.search(s)
    if m:
        month = MONTHS.get(m.group(2).lower().rstrip("."))
        if month:
            return _make(_year(int(m.group(3)), birth=birth, today=today), month, int(m.group(1)))
    m = _TEXTUAL_MDY.search(s)
    if m:
        month = MONTHS.get(m.group(1).lower().rstrip("."))
        if month:
            return _make(int(m.group(3)), month, int(m.group(2)))

    # 2) numeric
    m = _NUMERIC.search(s)
    if m:
        a, b, c = m.group(1), m.group(2), m.group(3)
        if len(a) == 4:  # ISO yyyy-mm-dd
            return _make(int(a), int(b), int(c))
        d, mo, y = int(a), int(b), _year(int(c), birth=birth, today=today)
        if mo > 12 and d <= 12:  # only month-first reading is possible
            d, mo = mo, d
        return _make(y, mo, d)

    # 3) compact ddmmyyyy / yyyymmdd
    m = re.search(r"(?<!\d)(\d{8})(?!\d)", s)
    if m:
        v = m.group(1)
        if v[:2] in ("19", "20"):
            r = _make(int(v[:4]), int(v[4:6]), int(v[6:]))
            if r:
                return r
        return _make(int(v[4:]), int(v[2:4]), int(v[:2]))
    return None


def parse_time(text: str | None) -> str | None:
    """'14:30', '14.30 WIB', 'pukul 2.30 PM' -> 'HH:MM'."""
    if not text:
        return None
    s = str(text).strip().lower()
    m = re.search(r"(?<!\d)(\d{1,2})\s*[:.h]\s*(\d{2})(?!\d)\s*(am|pm)?", s)
    if not m:
        m2 = re.search(r"(?<!\d)(\d{1,2})\s*(am|pm)", s)
        if not m2:
            return None
        hour, minute, ampm = int(m2.group(1)), 0, m2.group(2)
    else:
        hour, minute, ampm = int(m.group(1)), int(m.group(2)), m.group(3)
    if ampm == "pm" and hour < 12:
        hour += 12
    if ampm == "am" and hour == 12:
        hour = 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}:{minute:02d}"


def parse_exif_datetime(value: str | None) -> datetime | None:
    """EXIF 'YYYY:MM:DD HH:MM:SS' (local time, no zone)."""
    if not value:
        return None
    s = str(value).strip().replace("\x00", "")
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s[:19], fmt)
        except ValueError:
            continue
    return None
