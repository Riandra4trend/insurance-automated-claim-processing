"""Deterministic extractors per document type, working on OCR lines with coordinates.

They are always run (offline, explainable) and reconciled with the LLM extractor when the privacy gate allows
an LLM for the claim. Every candidate keeps its source lines so the UI can highlight the evidence.
"""
from __future__ import annotations

import re
from collections.abc import Callable

from app.extract.line_items import parse_line_items
from app.extract.lines import Candidate, DocText, find_labeled, find_pattern
from app.normalize.dates import parse_date
from app.normalize.money import parse_idr

Extracted = dict[str, Candidate]

_DATE_RX = re.compile(r"\d{1,2}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d{2,4}|\d{1,2}\s+[A-Za-z]{3,10}\.?\s+\d{4}|\d{4}-\d{2}-\d{2}")
_CITY_DATE = re.compile(r"^[A-Z][A-Za-z .]{2,30},\s*(\d{1,2}\s+[A-Za-z]{3,10}\.?\s+\d{4}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})\s*$")

KTP_LABELS = ["NIK", "NAMA", "TEMPAT/TGL LAHIR", "TEMPAT TGL LAHIR", "TTL", "JENIS KELAMIN", "GOL. DARAH", "GOL DARAH", "ALAMAT",
              "RT/RW", "KEL/DESA", "KELURAHAN", "KECAMATAN", "AGAMA", "STATUS PERKAWINAN", "PEKERJAAN", "KEWARGANEGARAAN",
              "BERLAKU HINGGA"]
SIM_LABELS = ["NO. SIM", "NOMOR SIM", "NAMA", "TEMPAT/TGL LAHIR", "TEMPAT TGL LAHIR", "ALAMAT", "PEKERJAAN", "GOLONGAN",
              "GOL. SIM", "BERLAKU S/D", "BERLAKU SAMPAI", "BERLAKU HINGGA", "BERLAKU"]
STNK_LABELS = ["NOMOR REGISTRASI", "NO. REGISTRASI", "NO REGISTRASI", "NOMOR POLISI", "NO. POLISI", "NAMA PEMILIK", "ALAMAT",
               "MERK", "TYPE", "TIPE", "JENIS", "MODEL", "TAHUN PEMBUATAN", "TAHUN PERAKITAN", "ISI SILINDER", "NOMOR RANGKA",
               "NO. RANGKA", "NOMOR RANGKA/NIK", "NOMOR MESIN", "NO. MESIN", "WARNA", "WARNA TNKB", "BAHAN BAKAR",
               "TAHUN REGISTRASI", "NOMOR BPKB", "NO. BPKB", "BERLAKU SAMPAI", "KODE LOKASI"]
POLICY_LABELS = ["NOMOR POLIS", "NO. POLIS", "POLICY NO", "POLICY NUMBER", "NAMA TERTANGGUNG", "TERTANGGUNG", "THE INSURED",
                 "PERIODE PERTANGGUNGAN", "PERIODE ASURANSI", "PERIOD OF INSURANCE", "JANGKA WAKTU", "JENIS PERTANGGUNGAN",
                 "JENIS JAMINAN", "KONDISI PERTANGGUNGAN", "COVERAGE", "HARGA PERTANGGUNGAN", "NILAI PERTANGGUNGAN",
                 "SUM INSURED", "RISIKO SENDIRI", "DEDUCTIBLE", "OWN RISK", "PERLUASAN JAMINAN", "PERLUASAN", "EXTENSIONS",
                 "NOMOR POLISI", "NO. POLISI", "NOMOR RANGKA", "NO. RANGKA", "NOMOR MESIN", "MERK/TYPE", "TAHUN", "PREMI",
                 "ALAMAT", "KENDARAAN"]
CLAIM_LABELS = ["NOMOR POLIS", "NO. POLIS", "NAMA PELAPOR", "NAMA TERTANGGUNG", "NAMA", "NOMOR POLISI", "NO. POLISI",
                "TANGGAL KEJADIAN", "TGL KEJADIAN", "HARI/TANGGAL KEJADIAN", "JAM KEJADIAN", "WAKTU KEJADIAN", "PUKUL",
                "LOKASI KEJADIAN", "TEMPAT KEJADIAN", "NAMA PENGEMUDI", "PENGEMUDI", "NO. SIM PENGEMUDI", "KRONOLOGI",
                "KRONOLOGIS", "KRONOLOGI KEJADIAN", "URAIAN KEJADIAN", "NO. HP", "NO HP", "TELEPON", "HANDPHONE",
                "TANDA TANGAN", "PENYEBAB", "BENGKEL"]
POLICE_LABELS = ["NOMOR", "NO.", "NOMOR LAPORAN", "TANGGAL LAPORAN", "WAKTU KEJADIAN", "TANGGAL KEJADIAN", "HARI/TANGGAL",
                 "TEMPAT KEJADIAN", "LOKASI", "NAMA PELAPOR", "PELAPOR", "TERLAPOR", "APA YANG TERJADI", "URAIAN"]
WORKSHOP_LABELS = ["NO. ESTIMASI", "NOMOR ESTIMASI", "NO. INVOICE", "NOMOR INVOICE", "INVOICE NO", "NO. FAKTUR", "NOMOR",
                   "TANGGAL", "TGL", "DATE", "NO. POLISI", "NOMOR POLISI", "SUBTOTAL", "SUB TOTAL", "DISKON", "DISCOUNT",
                   "POTONGAN", "PPN", "PPN 11%", "PPN 12%", "PAJAK", "TAX", "GRAND TOTAL", "TOTAL TAGIHAN", "JUMLAH TOTAL",
                   "TOTAL", "BENGKEL", "PELANGGAN", "CUSTOMER"]
KWITANSI_LABELS = ["NO.", "NOMOR", "TELAH TERIMA DARI", "SUDAH TERIMA DARI", "TERIMA DARI", "UANG SEJUMLAH", "BANYAKNYA UANG",
                   "TERBILANG", "UNTUK PEMBAYARAN", "GUNA MEMBAYAR", "JUMLAH", "RP"]
BANK_LABELS = ["NO. REKENING", "NOMOR REKENING", "NO REK", "NO. REK", "ACCOUNT NO", "ACCOUNT NUMBER", "NAMA NASABAH", "NAMA",
               "ACCOUNT NAME", "CABANG", "ALAMAT"]


def _put(out: Extracted, name: str, cand: Candidate | None) -> None:
    if cand is not None and cand.value not in (None, ""):
        out[name] = cand


def extract_ktp(doc: DocText) -> Extracted:
    out: Extracted = {}
    L = KTP_LABELS
    _put(out, "nik", find_labeled(doc, ["NIK"], all_labels=L) or find_pattern(doc, r"(?<!\d)\d{16}(?!\d)"))
    _put(out, "name", find_labeled(doc, ["NAMA"], all_labels=L))
    ttl = find_labeled(doc, ["TEMPAT/TGL LAHIR", "TEMPAT TGL LAHIR", "TTL"], all_labels=L)
    if ttl:
        text = str(ttl.value)
        m = _DATE_RX.search(text)
        if m:
            out["birth_date"] = Candidate(m.group(0), ttl.conf, ttl.lines)
            place = text[: m.start()].strip(" ,")
            if place:
                out["birth_place"] = Candidate(place, ttl.conf, ttl.lines)
        elif "," in text:
            out["birth_place"] = Candidate(text.split(",")[0].strip(), ttl.conf, ttl.lines)
    _put(out, "gender", find_labeled(doc, ["JENIS KELAMIN"], all_labels=L))
    _put(out, "address", find_labeled(doc, ["ALAMAT"], all_labels=L))
    _put(out, "rt_rw", find_labeled(doc, ["RT/RW"], all_labels=L))
    _put(out, "village", find_labeled(doc, ["KEL/DESA", "KELURAHAN"], all_labels=L))
    _put(out, "district", find_labeled(doc, ["KECAMATAN"], all_labels=L))
    _put(out, "valid_until", find_labeled(doc, ["BERLAKU HINGGA"], all_labels=L))
    prov = find_pattern(doc, r"^\s*PROVINSI\s+(.+)$", group=1)
    _put(out, "province", prov)
    if prov:  # the regency / city is printed on the line right under the province header
        line = prov.lines[0]
        nxt = doc.below(line)
        if nxt is not None and not nxt.upper.startswith("NIK"):
            out["city"] = Candidate(nxt.text.strip(), nxt.conf, [nxt])
    return out


def extract_sim(doc: DocText) -> Extracted:
    out: Extracted = {}
    L = SIM_LABELS
    _put(out, "sim_number", find_labeled(doc, ["NO. SIM", "NOMOR SIM"], all_labels=L) or find_pattern(doc, r"(?<!\d)\d{4}[- ]?\d{4}[- ]?\d{4,6}(?!\d)"))
    _put(out, "name", find_labeled(doc, ["NAMA"], all_labels=L))
    cls = find_labeled(doc, ["GOLONGAN", "GOL. SIM"], all_labels=L) or find_pattern(doc, r"\bSIM\s+(A UMUM|B1 UMUM|B2 UMUM|A|B1|B2|CII|CI|C|D)\b", group=1)
    _put(out, "sim_class", cls)
    _put(out, "expiry_date", find_labeled(doc, ["BERLAKU S/D", "BERLAKU SAMPAI", "BERLAKU HINGGA", "BERLAKU"], all_labels=L))
    ttl = find_labeled(doc, ["TEMPAT/TGL LAHIR", "TEMPAT TGL LAHIR"], all_labels=L)
    if ttl:
        m = _DATE_RX.search(str(ttl.value))
        if m:
            out["birth_date"] = Candidate(m.group(0), ttl.conf, ttl.lines)
    return out


def extract_stnk(doc: DocText) -> Extracted:
    out: Extracted = {}
    L = STNK_LABELS
    _put(out, "plate", find_labeled(doc, ["NOMOR REGISTRASI", "NO. REGISTRASI", "NO REGISTRASI", "NOMOR POLISI", "NO. POLISI"], all_labels=L))
    _put(out, "owner_name", find_labeled(doc, ["NAMA PEMILIK"], all_labels=L, allow_below=True))
    _put(out, "make", find_labeled(doc, ["MERK"], all_labels=L))
    _put(out, "model", find_labeled(doc, ["TYPE", "TIPE"], all_labels=L))
    _put(out, "vehicle_kind", find_labeled(doc, ["JENIS"], all_labels=L) or find_labeled(doc, ["MODEL"], all_labels=L))
    _put(out, "year", find_labeled(doc, ["TAHUN PEMBUATAN", "TAHUN PERAKITAN"], all_labels=L))
    _put(out, "cc", find_labeled(doc, ["ISI SILINDER"], all_labels=L))
    _put(out, "chassis_number", find_labeled(doc, ["NOMOR RANGKA/NIK", "NOMOR RANGKA", "NO. RANGKA"], all_labels=L)
         or find_pattern(doc, r"\b[A-HJ-NPR-Z0-9]{17}\b", flags=0))
    _put(out, "engine_number", find_labeled(doc, ["NOMOR MESIN", "NO. MESIN"], all_labels=L))
    _put(out, "color", find_labeled(doc, ["WARNA"], all_labels=L, exclude_prefixes=("WARNA TNKB",)))
    _put(out, "valid_until", find_labeled(doc, ["BERLAKU SAMPAI"], all_labels=L))
    return out


def _period(cand: Candidate | None) -> tuple[Candidate | None, Candidate | None]:
    if cand is None:
        return None, None
    dates = _DATE_RX.findall(str(cand.value))
    parsed = [d for d in dates if parse_date(d)]
    start = Candidate(parsed[0], cand.conf, cand.lines) if parsed else None
    end = Candidate(parsed[1], cand.conf, cand.lines) if len(parsed) > 1 else None
    return start, end


def extract_policy(doc: DocText) -> Extracted:
    out: Extracted = {}
    L = POLICY_LABELS
    _put(out, "policy_number", find_labeled(doc, ["NOMOR POLIS", "NO. POLIS", "POLICY NO", "POLICY NUMBER"], all_labels=L))
    _put(out, "insured_name", find_labeled(doc, ["NAMA TERTANGGUNG", "TERTANGGUNG", "THE INSURED"], all_labels=L))
    start, end = _period(find_labeled(doc, ["PERIODE PERTANGGUNGAN", "PERIODE ASURANSI", "PERIOD OF INSURANCE", "JANGKA WAKTU"], all_labels=L))
    _put(out, "period_start", start)
    _put(out, "period_end", end)
    _put(out, "coverage_type", find_labeled(doc, ["JENIS PERTANGGUNGAN", "JENIS JAMINAN", "KONDISI PERTANGGUNGAN", "COVERAGE"], all_labels=L))
    _put(out, "sum_insured", find_labeled(doc, ["HARGA PERTANGGUNGAN", "NILAI PERTANGGUNGAN", "SUM INSURED"], all_labels=L))
    _put(out, "deductible", find_labeled(doc, ["RISIKO SENDIRI", "DEDUCTIBLE", "OWN RISK"], all_labels=L))
    ext = find_labeled(doc, ["PERLUASAN JAMINAN", "PERLUASAN", "EXTENSIONS"], all_labels=L)
    if ext:
        lines = list(ext.lines)
        texts = [str(ext.value)]
        for nxt in doc.following(ext.lines[-1])[:6]:  # bullet list under the label
            if any(nxt.upper.startswith(lbl) for lbl in L if len(lbl) > 4):
                break
            if re.match(r"^\s*[-•*\d.)]+\s*\w", nxt.text) or len(nxt.text) < 60:
                texts.append(nxt.text)
                lines.append(nxt)
        out["extensions"] = Candidate("; ".join(texts), ext.conf, lines)
    _put(out, "plate", find_labeled(doc, ["NOMOR POLISI", "NO. POLISI"], all_labels=L))
    _put(out, "chassis_number", find_labeled(doc, ["NOMOR RANGKA", "NO. RANGKA"], all_labels=L))
    return out


def _multiline_after(doc: DocText, cand: Candidate | None, stop_labels: list[str], max_lines: int = 15) -> Candidate | None:
    if cand is None:
        return None
    texts = [str(cand.value)] if cand.value else []
    lines = list(cand.lines)
    for nxt in doc.following(cand.lines[-1])[:max_lines]:
        up = nxt.upper
        if any(up.startswith(s) for s in stop_labels) or re.match(r"^[A-Z /.]{3,30}\s*:", up):
            break
        texts.append(nxt.text)
        lines.append(nxt)
    text = " ".join(t for t in texts if t).strip()
    return Candidate(text, cand.conf, lines) if text else None


def extract_claim_form(doc: DocText) -> Extracted:
    out: Extracted = {}
    L = CLAIM_LABELS
    _put(out, "policy_number", find_labeled(doc, ["NOMOR POLIS", "NO. POLIS"], all_labels=L))
    _put(out, "claimant_name", find_labeled(doc, ["NAMA PELAPOR", "NAMA TERTANGGUNG", "NAMA"], all_labels=L))
    _put(out, "plate", find_labeled(doc, ["NOMOR POLISI", "NO. POLISI"], all_labels=L))
    _put(out, "incident_date", find_labeled(doc, ["TANGGAL KEJADIAN", "TGL KEJADIAN", "HARI/TANGGAL KEJADIAN"], all_labels=L))
    _put(out, "incident_time", find_labeled(doc, ["JAM KEJADIAN", "WAKTU KEJADIAN", "PUKUL"], all_labels=L))
    _put(out, "location", find_labeled(doc, ["LOKASI KEJADIAN", "TEMPAT KEJADIAN"], all_labels=L))
    _put(out, "driver_name", find_labeled(doc, ["NAMA PENGEMUDI", "PENGEMUDI"], all_labels=L))
    _put(out, "phone", find_labeled(doc, ["NO. HP", "NO HP", "TELEPON", "HANDPHONE"], all_labels=L))
    narrative = find_labeled(doc, ["KRONOLOGI KEJADIAN", "KRONOLOGIS", "KRONOLOGI", "URAIAN KEJADIAN"], all_labels=L, allow_right=False)
    if narrative is None:  # label alone on its line, text below
        for line in doc.lines:
            if line.upper.rstrip(" :") in ("KRONOLOGI", "KRONOLOGIS", "KRONOLOGI KEJADIAN", "URAIAN KEJADIAN"):
                narrative = Candidate("", line.conf, [line])
                break
    _put(out, "narrative", _multiline_after(doc, narrative, ["TANDA TANGAN", "DEMIKIAN", "HORMAT", "PELAPOR", "MENGETAHUI"]))
    return out


def extract_police(doc: DocText) -> Extracted:
    out: Extracted = {}
    L = POLICE_LABELS
    num = find_pattern(doc, r"\b((?:LP|STPL|LP/[AB]|B)/[\w./\-]*\d[\w./\-]*)", flags=re.IGNORECASE, group=1)
    if num is None:
        num = find_labeled(doc, ["NOMOR LAPORAN", "NOMOR", "NO."], all_labels=L)
    _put(out, "report_number", num)
    _put(out, "incident_date", find_labeled(doc, ["WAKTU KEJADIAN", "TANGGAL KEJADIAN", "HARI/TANGGAL"], all_labels=L))
    report_date = find_labeled(doc, ["TANGGAL LAPORAN"], all_labels=L)
    if report_date is None:  # "Jakarta, 29 September 2026" above the signature
        for line in reversed(doc.lines):
            m = _CITY_DATE.match(line.text.strip())
            if m:
                report_date = Candidate(m.group(1), line.conf * 0.9, [line], "pattern")
                break
    _put(out, "report_date", report_date)
    _put(out, "location", find_labeled(doc, ["TEMPAT KEJADIAN", "LOKASI"], all_labels=L))
    _put(out, "reporter_name", find_labeled(doc, ["NAMA PELAPOR", "PELAPOR"], all_labels=L))
    return out


def extract_workshop(doc: DocText) -> Extracted:
    out: Extracted = {}
    L = WORKSHOP_LABELS
    _put(out, "document_number", find_labeled(doc, ["NO. ESTIMASI", "NOMOR ESTIMASI", "NO. INVOICE", "NOMOR INVOICE", "INVOICE NO", "NO. FAKTUR", "NOMOR"], all_labels=L))
    _put(out, "document_date", find_labeled(doc, ["TANGGAL", "TGL", "DATE"], all_labels=L))
    _put(out, "plate", find_labeled(doc, ["NO. POLISI", "NOMOR POLISI"], all_labels=L))
    ws = find_labeled(doc, ["BENGKEL"], all_labels=L)
    if ws is None and doc.lines:
        first = doc.lines[0]
        if re.search(r"\b(BENGKEL|MOTOR|AUTO|SERVICE|GARAGE|BODY|CAR)\b", first.upper):
            ws = Candidate(first.text, first.conf * 0.8, [first], "pattern")
    _put(out, "workshop_name", ws)
    _put(out, "subtotal", find_labeled(doc, ["SUBTOTAL", "SUB TOTAL"], all_labels=L))
    _put(out, "discount", find_labeled(doc, ["DISKON", "DISCOUNT", "POTONGAN"], all_labels=L))
    tax = find_labeled(doc, ["PPN 11%", "PPN 12%", "PPN", "PAJAK", "TAX"], all_labels=L)
    if tax is not None:  # "PPN 11% : 1.000.000" -> keep the amount, not the rate
        amounts = re.findall(r"\d{1,3}(?:[.,]\d{3})+(?:,\d{2})?|\d{4,}", str(tax.value))
        if amounts:
            tax = Candidate(amounts[-1], tax.conf, tax.lines, tax.method)
    _put(out, "tax", tax)
    total = find_labeled(doc, ["GRAND TOTAL", "TOTAL TAGIHAN", "JUMLAH TOTAL"], all_labels=L, prefer_last=True) or find_labeled(
        doc, ["TOTAL"], all_labels=L, prefer_last=True, exclude_prefixes=("TOTAL JASA", "TOTAL PART", "TOTAL SUKU", "TOTAL CAT")
    )
    _put(out, "total", total)
    items = parse_line_items(doc)
    if items:
        conf = min(0.95, sum(l.conf for l in doc.lines) / max(1, len(doc.lines)))
        out["line_items"] = Candidate(items, conf, [], "table")  # each item carries its own page_id + bbox
    return out


def extract_kwitansi(doc: DocText) -> Extracted:
    out: Extracted = {}
    L = KWITANSI_LABELS
    _put(out, "document_number", find_labeled(doc, ["NOMOR", "NO."], all_labels=L))
    _put(out, "received_from", find_labeled(doc, ["TELAH TERIMA DARI", "SUDAH TERIMA DARI", "TERIMA DARI"], all_labels=L))
    words = find_labeled(doc, ["UANG SEJUMLAH", "BANYAKNYA UANG", "TERBILANG"], all_labels=L)
    _put(out, "amount_in_words", _multiline_after(doc, words, ["UNTUK", "GUNA", "RP", "JUMLAH"], max_lines=2))
    _put(out, "purpose", find_labeled(doc, ["UNTUK PEMBAYARAN", "GUNA MEMBAYAR"], all_labels=L))
    amount = None
    for line in doc.lines:
        m = re.match(r"^\s*(?:JUMLAH\s*[:=]?\s*)?RP\.?\s*(\d[\d.,]*?(?:[.,]-)?)\s*$", line.upper)
        if m and parse_idr(m.group(1)):
            amount = Candidate(m.group(1), line.conf, [line], "pattern")
    _put(out, "amount", amount or find_labeled(doc, ["JUMLAH"], all_labels=L))
    for line in reversed(doc.lines):
        m = _CITY_DATE.match(line.text.strip())
        if m:
            out["document_date"] = Candidate(m.group(1), line.conf * 0.9, [line], "pattern")
            break
    return out


def extract_bank_book(doc: DocText) -> Extracted:
    out: Extracted = {}
    L = BANK_LABELS
    bank = None
    for line in doc.lines[:8]:
        if re.search(r"\b(BANK|BCA|BRI|BNI|MANDIRI|BSI|BTN|CIMB|DANAMON|PERMATA|OCBC|PANIN|MAYBANK|BJB|BTPN)\b", line.upper):
            bank = Candidate(line.text, line.conf, [line], "pattern")
            break
    _put(out, "bank_name", bank)
    _put(out, "account_number", find_labeled(doc, ["NO. REKENING", "NOMOR REKENING", "NO. REK", "NO REK", "ACCOUNT NO", "ACCOUNT NUMBER"], all_labels=L))
    _put(out, "account_holder", find_labeled(doc, ["NAMA NASABAH", "ACCOUNT NAME", "NAMA"], all_labels=L))
    return out


EXTRACTORS: dict[str, Callable[[DocText], Extracted]] = {
    "KTP": extract_ktp,
    "SIM": extract_sim,
    "STNK": extract_stnk,
    "POLICY_SCHEDULE": extract_policy,
    "CLAIM_FORM": extract_claim_form,
    "POLICE_REPORT": extract_police,
    "REPAIR_ESTIMATE": extract_workshop,
    "INVOICE": extract_workshop,
    "KWITANSI": extract_kwitansi,
    "BANK_BOOK": extract_bank_book,
}

# Lines on a KTP that must not be stored (data minimisation): the value after these labels is redacted.
KTP_REDACT_LABELS = ["AGAMA", "STATUS PERKAWINAN", "PEKERJAAN"]
