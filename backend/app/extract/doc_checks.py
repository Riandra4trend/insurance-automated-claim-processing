"""Checks derived from the current field values of each document (recomputed after every officer correction):
missing / low-confidence key fields, NIK structure vs printed birth date and gender, plate and VIN format,
estimate/invoice arithmetic (CL-FR-24) and kwitansi amount-in-words."""
from __future__ import annotations

from datetime import date
from typing import Any

from app.enums import CheckCategory, CheckStatus, FieldStatus, Severity
from app.models import Document, ExtractedField
from app.normalize.nik import compare_nik_birthdate, compare_nik_gender, parse_nik
from app.normalize.terbilang import parse_terbilang

CheckSpec = dict[str, Any]


def _ev(doc: Document, f: ExtractedField | None = None, bbox=None, page_id=None) -> dict[str, Any]:
    return {"document_id": doc.id, "doc_type": doc.doc_type, "field_id": f.id if f else None,
            "field": f.field_name if f else None, "page_id": page_id or (f.page_id if f else None), "bbox": bbox or (f.bbox if f else None)}


def _check(category, code, status, severity, params, evidence) -> CheckSpec:
    return {"category": category, "code": code, "status": status, "severity": severity, "params": params, "evidence": evidence}


def _tolerance(amount: int, settings: dict[str, Any]) -> float:
    return max(float(settings.get("arithmetic_tolerance_idr", 1000)), abs(amount) * float(settings.get("arithmetic_tolerance_pct", 0.005)))


def arithmetic_checks(doc: Document, fields: dict[str, ExtractedField], settings: dict[str, Any]) -> list[CheckSpec]:
    out: list[CheckSpec] = []
    items_f = fields.get("line_items")
    items = items_f.value if items_f and isinstance(items_f.value, list) else []
    val = lambda n: fields[n].value if n in fields and isinstance(fields[n].value, int) else None  # noqa: E731
    subtotal, discount, tax, total = val("subtotal"), val("discount") or 0, val("tax"), val("total")
    problems = 0
    for item in items:
        qty, unit, line_total = item.get("qty"), item.get("unit_price"), item.get("total")
        if isinstance(qty, (int, float)) and isinstance(unit, int) and isinstance(line_total, int):
            if abs(qty * unit - line_total) > _tolerance(line_total, settings):
                problems += 1
                out.append(_check(CheckCategory.ARITHMETIC, "ARITH_LINE_TOTAL_MISMATCH", CheckStatus.FAIL, Severity.MEDIUM,
                                  {"doc_type": doc.doc_type, "line": item.get("line"), "qty": qty, "unit_price": unit, "total": line_total},
                                  [_ev(doc, items_f, item.get("bbox"), item.get("page_id"))]))
    lines_sum = sum(int(i["total"]) for i in items if isinstance(i.get("total"), int)) if items else None
    if lines_sum is not None and subtotal is not None and abs(lines_sum - subtotal) > _tolerance(subtotal, settings):
        problems += 1
        out.append(_check(CheckCategory.ARITHMETIC, "ARITH_SUBTOTAL_MISMATCH", CheckStatus.FAIL, Severity.MEDIUM,
                          {"doc_type": doc.doc_type, "computed": lines_sum, "stated": subtotal}, [_ev(doc, fields.get("subtotal"))]))
    base = (subtotal if subtotal is not None else lines_sum)
    if base is not None and tax is not None and tax > 0:
        taxable = base - discount
        rates = settings.get("accepted_tax_rates") or [0.11, 0.12]
        # PPN 12% on DPP 11/12 (2025 rule) is effectively 11%; accept any configured rate within tolerance
        if not any(abs(taxable * r - tax) <= _tolerance(tax, settings) + 1 for r in list(rates) + [0.12 * 11 / 12]):
            problems += 1
            out.append(_check(CheckCategory.ARITHMETIC, "ARITH_TAX_MISMATCH", CheckStatus.FAIL, Severity.MEDIUM,
                              {"doc_type": doc.doc_type, "stated": tax, "base": taxable}, [_ev(doc, fields.get("tax"))]))
    if base is not None and total is not None:
        computed = base - discount + (tax or 0)
        if abs(computed - total) > _tolerance(total, settings):
            problems += 1
            out.append(_check(CheckCategory.ARITHMETIC, "ARITH_TOTAL_MISMATCH", CheckStatus.FAIL, Severity.MEDIUM,
                              {"doc_type": doc.doc_type, "computed": computed, "stated": total}, [_ev(doc, fields.get("total"))]))
    if not problems and items and total is not None:
        out.append(_check(CheckCategory.ARITHMETIC, "ARITH_OK", CheckStatus.PASS, Severity.LOW, {"doc_type": doc.doc_type}, [_ev(doc, fields.get("total"))]))
    return out


def document_checks(doc: Document, fields: list[ExtractedField], settings: dict[str, Any], today: date | None = None) -> list[CheckSpec]:
    by_name = {f.field_name: f for f in fields}
    out: list[CheckSpec] = []
    if doc.extraction_status == "NEEDS_HUMAN":
        out.append(_check(CheckCategory.EXTRACTION, "EXTRACTION_NEEDS_HUMAN", CheckStatus.WARN, Severity.MEDIUM, {"doc_type": doc.doc_type}, [_ev(doc)]))
    min_conf = float(settings.get("key_field_min_confidence", 0.85))
    for f in fields:
        if not f.is_key_field:
            continue
        if f.status == FieldStatus.MISSING:
            out.append(_check(CheckCategory.EXTRACTION, "FIELD_MISSING", CheckStatus.WARN, Severity.MEDIUM, {"field": f.field_name, "doc_type": doc.doc_type}, [_ev(doc, f)]))
        elif f.status == FieldStatus.NEEDS_REVIEW and f.confidence < min_conf:
            out.append(_check(CheckCategory.EXTRACTION, "FIELD_LOW_CONFIDENCE", CheckStatus.INFO, Severity.LOW,
                              {"field": f.field_name, "doc_type": doc.doc_type, "confidence": f.confidence}, [_ev(doc, f)]))

    if doc.doc_type in ("KTP",):
        nik_f = by_name.get("nik")
        if nik_f and nik_f.value:
            info = parse_nik(str(nik_f.value), today)
            if not info.valid:
                out.append(_check(CheckCategory.EXTRACTION, "NIK_INVALID", CheckStatus.FAIL, Severity.HIGH, {"errors": info.errors}, [_ev(doc, nik_f)]))
            bd_f = by_name.get("birth_date")
            if bd_f and bd_f.value:
                try:
                    printed = date.fromisoformat(str(bd_f.value))
                except ValueError:
                    printed = None
                same = compare_nik_birthdate(info, printed)
                if same is False:
                    out.append(_check(CheckCategory.EXTRACTION, "NIK_BIRTHDATE_MISMATCH", CheckStatus.FAIL, Severity.HIGH,
                                      {"nik_date": info.birth_date.isoformat() if info.birth_date else None, "printed_date": str(bd_f.value)},
                                      [_ev(doc, nik_f), _ev(doc, bd_f)]))
            g_f = by_name.get("gender")
            if g_f and g_f.value:
                same_g = compare_nik_gender(info, {"F": "PEREMPUAN", "M": "LAKI-LAKI"}.get(str(g_f.value), str(g_f.value)))
                if same_g is False:
                    out.append(_check(CheckCategory.EXTRACTION, "NIK_GENDER_MISMATCH", CheckStatus.WARN, Severity.MEDIUM, {}, [_ev(doc, nik_f), _ev(doc, g_f)]))

    for name in ("plate",):
        f = by_name.get(name)
        if f and f.value and not (f.validation or {}).get("valid", True):
            out.append(_check(CheckCategory.EXTRACTION, "PLATE_INVALID_FORMAT", CheckStatus.WARN, Severity.LOW, {"value": f.value}, [_ev(doc, f)]))
    ch = by_name.get("chassis_number")
    if ch and ch.value and (ch.validation or {}).get("format") == "NON_STANDARD":
        out.append(_check(CheckCategory.EXTRACTION, "CHASSIS_INVALID_FORMAT", CheckStatus.INFO, Severity.LOW, {"value": ch.value}, [_ev(doc, ch)]))

    if doc.doc_type in ("REPAIR_ESTIMATE", "INVOICE"):
        out.extend(arithmetic_checks(doc, by_name, settings))
    if doc.doc_type == "KWITANSI":
        amount_f, words_f = by_name.get("amount"), by_name.get("amount_in_words")
        if amount_f and isinstance(amount_f.value, int) and words_f and words_f.value:
            words_value = parse_terbilang(str(words_f.value))
            if words_value is not None:
                if abs(words_value - amount_f.value) > 1:
                    out.append(_check(CheckCategory.ARITHMETIC, "TERBILANG_MISMATCH", CheckStatus.FAIL, Severity.MEDIUM,
                                      {"words": words_value, "amount": amount_f.value}, [_ev(doc, words_f), _ev(doc, amount_f)]))
                else:
                    out.append(_check(CheckCategory.ARITHMETIC, "TERBILANG_MATCH", CheckStatus.PASS, Severity.LOW, {}, [_ev(doc, words_f)]))
    return out
