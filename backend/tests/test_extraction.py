"""Extraction on digital PDFs (text layer, fast) and document-level checks."""
from datetime import date

import pymupdf

from app.demo import synthetic as S
from app.extract.doc_checks import arithmetic_checks, document_checks
from app.extract.fields import normalize_value, parse_extensions, parse_sim_class
from app.extract.line_items import parse_line_items
from app.extract.lines import DocText, find_labeled, label_end
from app.extract.rule_extractors import extract_claim_form, extract_kwitansi, extract_policy, extract_workshop
from app.ocr.pdf_text import extract_text_layer


def _doc(pdf: bytes) -> DocText:
    d = pymupdf.open(stream=pdf, filetype="pdf")
    pages = []
    for i in range(d.page_count):
        res = extract_text_layer(d.load_page(i))
        pages.append((f"p{i}", [l.to_dict() for l in res.lines] if res else []))
    return DocText(pages)


def _values(doc_type_fn, pdf, kinds):
    out = doc_type_fn(_doc(pdf))
    return {k: normalize_value(kinds[k], out[k].value).value for k in kinds if k in out}


def test_label_matching_is_tolerant_but_specific():
    assert label_end("NO.RANGKA : MHKA", "NO. RANGKA") is not None
    assert label_end("Tempat / Tgl Lahir : JAKARTA", "TEMPAT/TGL LAHIR") is not None
    assert label_end("NAMAKU : X", "NAMA") is None
    doc = DocText([("p", [{"id": "L0", "text": "Nama Nasabah : SITI", "conf": 1, "bbox": [0, 0, 1, 0.1]}])])
    assert find_labeled(doc, ["NAMA", "NAMA NASABAH"]).value == "SITI"  # longest label wins


def test_policy_schedule_extraction():
    car = S.Car("B 1234 XYZ", "TOYOTA", "AVANZA", 2021, 1329, "MHKA1BA3JMK123456", "1NRF123456", "SILVER", "SILVER")
    pdf = S.policy_schedule("MV-2026-000101", "SITI RAHAYU", date(2026, 3, 1), date(2027, 3, 1), "COMPREHENSIVE", 220_000_000, 300_000,
                            ["FLOOD", "RSMDCC", "TPL"], car)
    v = _values(extract_policy, pdf, {"policy_number": "policy_number", "insured_name": "name", "period_start": "date", "period_end": "date",
                                      "coverage_type": "coverage_type", "sum_insured": "money", "deductible": "money", "extensions": "extensions",
                                      "plate": "plate", "chassis_number": "chassis"})
    assert v == {"policy_number": "MV-2026-000101", "insured_name": "SITI RAHAYU", "period_start": "2026-03-01", "period_end": "2027-03-01",
                 "coverage_type": "COMPREHENSIVE", "sum_insured": 220_000_000, "deductible": 300_000, "extensions": ["FLOOD", "RSMDCC", "TPL"],
                 "plate": "B 1234 XYZ", "chassis_number": "MHKA1BA3JMK123456"}


def test_claim_form_multiline_narrative():
    p = S.Person("SITI RAHAYU", "3174055708900003", "JAKARTA", date(1990, 8, 17), "PEREMPUAN", "JL", "1/1", "V", "D", "C", "DKI JAKARTA", "0812")
    pdf = S.claim_form("MV-2026-000101", p, "B 1234 XYZ", date(2026, 9, 28), "17.30", "Jl. Sudirman", "SITI RAHAYU",
                       ["Saat berhenti di lampu merah, kendaraan saya", "ditabrak dari belakang oleh sepeda motor."])
    out = extract_claim_form(_doc(pdf))
    assert normalize_value("date", out["incident_date"].value).value == "2026-09-28"
    assert normalize_value("time", out["incident_time"].value).value == "17:30"
    assert "ditabrak dari belakang" in out["narrative"].value and "lampu merah" in out["narrative"].value
    assert out["incident_date"].bbox is not None and out["incident_date"].page_id == "p0"


def test_invoice_line_items_and_arithmetic():
    items = [S.Item("Bumper depan (ganti)", 1, 3_600_000), S.Item("Lampu depan kanan (ganti)", 1, 7_400_000), S.Item("Cat bumper depan", 2, 500_000)]
    pdf = S.workshop_doc("INVOICE", "INV-1", date(2026, 10, 1), "D 1789 ABC", items)
    doc = _doc(pdf)
    rows = parse_line_items(doc)
    assert [(r["line"], r["qty"], r["unit_price"], r["total"]) for r in rows] == [(1, 1, 3_600_000, 3_600_000), (2, 1, 7_400_000, 7_400_000), (3, 2, 500_000, 1_000_000)]
    assert rows[0]["kind"] == "PART" and rows[2]["kind"] == "PAINT"
    out = extract_workshop(doc)
    assert normalize_value("money", out["total"].value).value == 13_320_000  # 12.0M + 11% PPN

    class F:  # minimal ExtractedField stand-in
        def __init__(self, name, value):
            self.id, self.field_name, self.value, self.page_id, self.bbox = name, name, value, "p0", None

    class D:
        id, doc_type = "d1", "INVOICE"

    ok = arithmetic_checks(D(), {"line_items": F("line_items", rows), "subtotal": F("subtotal", 12_000_000), "tax": F("tax", 1_320_000),
                                 "total": F("total", 13_320_000)}, {})
    assert [c["code"] for c in ok] == ["ARITH_OK"]
    wrong = arithmetic_checks(D(), {"line_items": F("line_items", rows), "subtotal": F("subtotal", 12_500_000), "tax": F("tax", 900_000),
                                    "total": F("total", 15_000_000)}, {})
    assert {c["code"] for c in wrong} == {"ARITH_SUBTOTAL_MISMATCH", "ARITH_TAX_MISMATCH", "ARITH_TOTAL_MISMATCH"}


def test_kwitansi_terbilang_check():
    pdf = S.kwitansi("KW-1", "PT ASURANSI CONTOH", 3_274_500, "Perbaikan", date(2026, 10, 1), words_amount=3_247_500)
    out = extract_kwitansi(_doc(pdf))

    class F:
        def __init__(self, name, value):
            self.id, self.field_name, self.value, self.page_id, self.bbox, self.is_key_field, self.status = name, name, value, "p0", None, False, "EXTRACTED"
            self.confidence, self.validation = 1.0, {}

    class D:
        id, doc_type, extraction_status = "d1", "KWITANSI", "DONE"

    fields = [F("amount", normalize_value("money", out["amount"].value).value), F("amount_in_words", out["amount_in_words"].value)]
    codes = {c["code"] for c in document_checks(D(), fields, {})}
    assert "TERBILANG_MISMATCH" in codes


def test_field_parsers():
    assert parse_extensions("Banjir; Huru-hara (RSMDCC); TJH Pihak Ketiga") == ["FLOOD", "RSMDCC", "TPL"]
    assert parse_extensions("Tidak termasuk banjir") == []
    assert parse_sim_class("SIM B1 UMUM") == "B1 UMUM" and parse_sim_class("Golongan C1") == "CI"
    assert normalize_value("nik", "3174055708900003").valid
    assert normalize_value("plate", "8 1234 XYZ").value == "B 1234 XYZ"
    assert normalize_value("date_or_lifetime", "SEUMUR HIDUP").value == "LIFETIME"


def test_rules_and_llm_reconciliation():
    from app.enums import FieldSource
    from app.extract.lines import Candidate, Line
    from app.extract.service import reconcile
    from app.extract.specs import FieldSpec

    line = Line("p0:L1", "p0", 0, "NIK : 3174055708900003", 0.98, [0.1, 0.1, 0.5, 0.15])
    spec = FieldSpec("nik", "nik", key=True)
    today = date(2026, 10, 5)
    cand, norm, source, conf, extra = reconcile(spec, Candidate("3174055708900003", 0.98, [line]), Candidate("3174055708900003", 0.9, [line], "llm"), today)
    assert source == FieldSource.RULES_LLM_AGREE and conf >= 0.95 and norm.valid
    cand, norm, source, conf, extra = reconcile(spec, Candidate("3174055708900003", 0.98, [line]), Candidate("3174055708900004", 0.9, [line], "llm"), today)
    assert source == FieldSource.LLM and conf <= 0.6 and extra["alternative"]["rules"] == "3174055708900003"  # disagreement -> human review
    cand, norm, source, conf, extra = reconcile(spec, Candidate("31740557089", 0.98, [line]), Candidate("3174055708900003", 0.9, [line], "llm"), today)
    assert source == FieldSource.LLM and norm.value == "3174055708900003"  # the valid reading wins
    cand, norm, source, conf, extra = reconcile(spec, None, None, today)
    assert cand is None and conf == 0.0
