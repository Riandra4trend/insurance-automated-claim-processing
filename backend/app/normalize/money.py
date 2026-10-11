"""IDR amount parsing and formatting.

Amounts are stored as whole rupiah (int). Handles "Rp18.500.000", "Rp 18.500.000,00", "IDR 18,500,000",
"18.500.000,-", "(1.500.000)", "Rp 18,5 juta", "18.5jt", "2 M" (miliar), "500 rb", "18 500 000".
Note: in Indonesian documents "M" means miliar (10^9); English "million" must be written out.
"""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

_UNITS: dict[str, int] = {
    "triliun": 10**12, "trilyun": 10**12,
    "miliar": 10**9, "milyar": 10**9, "billion": 10**9, "bn": 10**9, "m": 10**9, "b": 10**9,
    "juta": 10**6, "jt": 10**6, "jta": 10**6, "million": 10**6, "mio": 10**6, "mn": 10**6,
    "ribu": 10**3, "rb": 10**3, "thousand": 10**3, "k": 10**3,
}
_SUFFIX = re.compile(r"(?<=[0-9.,])([a-z]+)\.?$")
_CURRENCY = re.compile(r"\b(rp|idr|rupiah)\b\.?|rp\.?", re.IGNORECASE)


def parse_idr(text: str | int | float | None) -> int | None:
    if text is None:
        return None
    if isinstance(text, bool):
        return None
    if isinstance(text, int):
        return text
    if isinstance(text, float):
        return int(Decimal(str(text)).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    s = str(text).strip().lower()
    if not s:
        return None
    negative = s.startswith("-") or (s.startswith("(") and s.endswith(")"))
    s = s.strip("()").lstrip("-").strip()
    s = _CURRENCY.sub(" ", s)
    s = re.sub(r"[,.]\s*-+\s*$", "", s)  # "18.500.000,-"
    s = s.replace(" ", " ").strip(" :=")

    multiplier = 1
    compact = s.replace(" ", "")
    m = _SUFFIX.search(compact)
    if m and m.group(1) in _UNITS:
        multiplier = _UNITS[m.group(1)]
        compact = compact[: m.start()]
    # "18 500 000" (space thousands) is covered by removing spaces above.
    number = re.sub(r"[^0-9.,]", "", compact)
    if not number or not re.search(r"\d", number):
        return None
    number = number.strip(".,")

    dots, commas = number.count("."), number.count(",")
    if dots and commas:
        dec_sep = "." if number.rfind(".") > number.rfind(",") else ","
        thou_sep = "," if dec_sep == "." else "."
        int_part, _, frac = number.rpartition(dec_sep)
        if len(frac) == 3 and number.count(dec_sep) > 1:  # both used as thousands?? treat all as thousands
            normalized = number.replace(".", "").replace(",", "")
        else:
            normalized = int_part.replace(thou_sep, "") + "." + frac
    elif dots or commas:
        sep = "." if dots else ","
        parts = number.split(sep)
        if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3 and multiplier == 1) or (
            len(parts) == 2 and len(parts[1]) == 3 and len(parts[0]) >= 1 and multiplier > 1 and sep == "."
        ):
            normalized = "".join(parts)  # thousands separators
        else:
            normalized = parts[0] + "." + parts[1]
    else:
        normalized = number
    try:
        value = Decimal(normalized) * multiplier
    except InvalidOperation:
        return None
    result = int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return -result if negative else result


def format_idr(amount: int | None, locale: str = "id") -> str:
    if amount is None:
        return "-"
    sign = "-" if amount < 0 else ""
    grouped = f"{abs(int(amount)):,}"
    if locale == "id":
        grouped = grouped.replace(",", ".")
    return f"{sign}Rp{grouped}"


def format_idr_short(amount: int | None, locale: str = "id") -> str:
    """Rp18,5 jt / Rp18.5M — for ranges on cards."""
    if amount is None:
        return "-"
    if abs(amount) >= 10**9:
        value, unit = amount / 10**9, ("M" if locale == "id" else "B")
    elif abs(amount) >= 10**6:
        value, unit = amount / 10**6, ("jt" if locale == "id" else "M")
    elif abs(amount) >= 10**3:
        value, unit = amount / 10**3, ("rb" if locale == "id" else "K")
    else:
        return format_idr(amount, locale)
    text = f"{value:.1f}".rstrip("0").rstrip(".")
    if locale == "id":
        text = text.replace(".", ",")
    return f"Rp{text}{' ' if locale == 'id' else ''}{unit}"
