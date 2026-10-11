"""Table rows from repair estimates and invoices: description, kind, qty, unit price, line total."""
from __future__ import annotations

import re
from typing import Any

from app.extract.lines import DocText, Line
from app.normalize.money import parse_idr
from app.ocr.types import union_bbox

HEADER_WORDS = {"NO", "URAIAN", "DESKRIPSI", "DESCRIPTION", "ITEM", "NAMA", "PART", "QTY", "JML", "KUANTITAS", "HARGA",
                "SATUAN", "UNIT", "TOTAL", "JUMLAH", "AMOUNT", "PRICE", "KETERANGAN"}
SUMMARY_PREFIXES = ("SUBTOTAL", "SUB TOTAL", "TOTAL", "GRAND TOTAL", "PPN", "PAJAK", "TAX", "VAT", "DISKON", "DISCOUNT",
                    "POTONGAN", "JUMLAH TOTAL", "JUMLAH", "TERBILANG", "CATATAN", "MATERAI", "DPP", "UANG MUKA")
SECTION_KINDS = [
    ("PART", ("SUKU CADANG", "SPAREPART", "SPARE PART", "PARTS", "PART")),
    ("LABOR", ("JASA", "ONGKOS", "LABOR", "LABOUR", "PEKERJAAN")),
    ("PAINT", ("PENGECATAN", "PAINT", "CAT")),
]
LABOR_WORDS = ("JASA", "ONGKOS", "KETOK", "BONGKAR", "PASANG", "PERBAIKAN", "LABOR", "REPAIR", "SPOORING", "BALANCING", "LAS ")
PAINT_WORDS = ("CAT ", "PENGECATAN", "PAINT", "POLES", "CLEAR COAT", "DEMPUL")
_AMOUNT = re.compile(r"^(?:RP\.?)?\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?(?:,-|\.-)?$|^(?:RP\.?)?\d{4,}(?:,-|\.-)?$", re.IGNORECASE)
_QTY = re.compile(r"^(\d{1,3})(?:\s*(PCS|PC|SET|UNIT|BH|BUAH|LBR|PANEL|X|JAM|HRS?))?$", re.IGNORECASE)
_LINE_NO = re.compile(r"^(\d{1,3})[.)]?$")


def _rows(doc: DocText) -> list[list[Line]]:
    rows: list[list[Line]] = []
    for line in doc.lines:
        if rows:
            ref = rows[-1][0]
            if ref.page_id == line.page_id and abs(line.cy - ref.cy) < 0.5 * min(line.height, ref.height):
                rows[-1].append(line)
                continue
        rows.append([line])
    return [sorted(r, key=lambda l: l.bbox[0]) for r in rows]


def _is_header(text: str) -> bool:
    words = set(re.findall(r"[A-Z]+", text.upper()))
    return len(words & HEADER_WORDS) >= 3


def _section(text: str) -> str | None:
    up = text.upper().strip(" :")
    for kind, words in SECTION_KINDS:
        if any(up == w or up.startswith(w + " ") or up.endswith(" " + w) for w in words) and len(up) <= 30:
            return kind
    return None


def _kind_for(description: str, section: str | None) -> str:
    up = " " + description.upper() + " "
    if any(w in up for w in PAINT_WORDS):
        return "PAINT"
    if any(w in up for w in LABOR_WORDS):
        return "LABOR"
    return section or "PART"


def parse_line_items(doc: DocText) -> list[dict[str, Any]]:
    rows = _rows(doc)
    start = 0
    for i, row in enumerate(rows):
        if _is_header(" ".join(l.text for l in row)):
            start = i + 1
            break
    items: list[dict[str, Any]] = []
    section: str | None = None
    for row in rows[start:]:
        text = " ".join(l.text for l in row).strip()
        upper = text.upper()
        if not text:
            continue
        if upper.startswith(SUMMARY_PREFIXES):
            continue
        tokens = [t for t in re.split(r"\s+", text) if t]
        amounts: list[int] = []
        qty: int | None = None
        line_no: int | None = None
        desc_tokens: list[str] = []
        for idx, tok in enumerate(tokens):
            clean = tok.strip("|")
            if not clean or clean.upper() in ("RP", "RP.", "IDR", "@", "X"):
                continue
            if _AMOUNT.match(clean):
                value = parse_idr(clean)
                if value is not None:
                    amounts.append(value)
                    continue
            if idx == 0 and _LINE_NO.match(clean) and len(tokens) > 1 and re.search(r"[A-Za-z]", tokens[1]):
                line_no = int(_LINE_NO.match(clean).group(1))
                continue
            m = _QTY.match(clean)
            if m and desc_tokens and not amounts:
                qty = int(m.group(1))
                continue
            if not amounts:
                desc_tokens.append(clean)
        description = " ".join(desc_tokens).strip(" -:")
        if not amounts:
            sec = _section(text)
            if sec:
                section = sec
            elif items and description and not re.search(r"\d{4,}", description):
                items[-1]["description"] = (items[-1]["description"] + " " + description).strip()  # wrapped description
            continue
        if not description:
            continue
        total = amounts[-1]
        unit_price = amounts[-2] if len(amounts) >= 2 else None
        if qty is None:
            qty = max(1, round(total / unit_price)) if unit_price else 1
        if unit_price is None:
            unit_price = round(total / qty) if qty else total
        items.append({
            "line": line_no or len(items) + 1,
            "description": description,
            "kind": _kind_for(description, section),
            "qty": qty,
            "unit_price": unit_price,
            "total": total,
            "page_id": row[0].page_id,
            "bbox": union_bbox([l.bbox for l in row]),
        })
    return items
