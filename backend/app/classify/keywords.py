"""Keyword evidence for document types (works on OCR output, no model needed)."""
from __future__ import annotations

import math
import re

from rapidfuzz import fuzz

from app.enums import DocType

KEYWORDS: dict[str, list[tuple[str, float]]] = {
    DocType.KTP: [
        ("KARTU TANDA PENDUDUK", 3.0), ("NIK", 2.0), ("PROVINSI", 1.5), ("KEWARGANEGARAAN", 1.5), ("BERLAKU HINGGA", 1.0),
        ("GOL. DARAH", 1.5), ("GOL DARAH", 1.5), ("STATUS PERKAWINAN", 1.5), ("KEL/DESA", 1.5), ("TEMPAT/TGL LAHIR", 1.5),
        ("RT/RW", 1.0), ("SEUMUR HIDUP", 1.0),
    ],
    DocType.SIM: [
        ("SURAT IZIN MENGEMUDI", 3.0), ("DRIVING LICENSE", 2.0), ("DRIVING LICENCE", 2.0), ("SIM A", 1.5), ("SIM C", 1.5),
        ("SIM B1", 1.5), ("SIM B2", 1.5), ("NO. SIM", 1.5), ("NOMOR SIM", 1.5), ("GOLONGAN SIM", 1.5), ("POLRI", 0.5),
    ],
    DocType.STNK: [
        ("SURAT TANDA NOMOR KENDARAAN", 3.0), ("STNK", 2.0), ("NOMOR RANGKA", 1.5), ("NO. RANGKA", 1.5), ("NOMOR MESIN", 1.5),
        ("NO. MESIN", 1.5), ("ISI SILINDER", 1.5), ("WARNA TNKB", 1.5), ("TAHUN PEMBUATAN", 1.5), ("BAHAN BAKAR", 1.0),
        ("NAMA PEMILIK", 1.0), ("NOMOR REGISTRASI", 1.5),
    ],
    DocType.POLICY_SCHEDULE: [
        ("IKHTISAR POLIS", 3.0), ("POLICY SCHEDULE", 3.0), ("SCHEDULE OF INSURANCE", 2.0), ("NOMOR POLIS", 1.5), ("POLICY NO", 1.5),
        ("HARGA PERTANGGUNGAN", 2.0), ("SUM INSURED", 2.0), ("PERIODE PERTANGGUNGAN", 2.0), ("PERIOD OF INSURANCE", 2.0),
        ("TERTANGGUNG", 1.0), ("RISIKO SENDIRI", 1.5), ("DEDUCTIBLE", 1.5), ("PREMI", 1.0), ("PERLUASAN JAMINAN", 1.5),
    ],
    DocType.CLAIM_FORM: [
        ("FORMULIR KLAIM", 3.0), ("CLAIM FORM", 3.0), ("LAPORAN KLAIM", 2.0), ("KRONOLOGI", 2.0), ("KRONOLOGIS", 2.0),
        ("CHRONOLOGY", 2.0), ("TANGGAL KEJADIAN", 1.5), ("LOKASI KEJADIAN", 1.5), ("NAMA PENGEMUDI", 1.0), ("TANDA TANGAN PELAPOR", 1.0),
    ],
    DocType.POLICE_REPORT: [
        ("LAPORAN POLISI", 3.0), ("SURAT TANDA PENERIMAAN LAPORAN", 3.0), ("STPL", 2.0), ("KEPOLISIAN NEGARA REPUBLIK INDONESIA", 1.5),
        ("KEPOLISIAN RESOR", 1.5), ("POLRES", 1.0), ("POLSEK", 1.0), ("PELAPOR", 1.0), ("TERLAPOR", 1.0),
    ],
    DocType.REPAIR_ESTIMATE: [
        ("ESTIMASI", 2.5), ("ESTIMATE", 2.5), ("PERKIRAAN BIAYA", 2.5), ("BIAYA PERBAIKAN", 2.0), ("NO. ESTIMASI", 1.5), ("SUKU CADANG", 1.0),
        ("SPAREPART", 1.0), ("ONGKOS KERJA", 1.0), ("JASA", 0.5), ("BENGKEL", 0.5),
    ],
    DocType.INVOICE: [
        ("INVOICE", 3.0), ("FAKTUR", 2.5), ("TAGIHAN", 2.0), ("NO. INVOICE", 2.0), ("JATUH TEMPO", 1.0), ("DUE DATE", 1.0), ("GRAND TOTAL", 0.5),
        ("PPN", 0.5), ("BENGKEL", 0.5),
    ],
    DocType.KWITANSI: [
        ("KWITANSI", 3.0), ("KUITANSI", 3.0), ("RECEIPT", 2.0), ("TELAH TERIMA DARI", 2.5), ("SUDAH TERIMA DARI", 2.5),
        ("UANG SEJUMLAH", 2.0), ("TERBILANG", 1.5), ("UNTUK PEMBAYARAN", 1.5), ("GUNA MEMBAYAR", 1.5),
    ],
    DocType.BANK_BOOK: [
        ("BUKU TABUNGAN", 3.0), ("TABUNGAN", 1.5), ("NO. REKENING", 2.0), ("NOMOR REKENING", 2.0), ("ACCOUNT NO", 1.5),
        ("NAMA NASABAH", 1.5), ("CABANG", 0.5),
    ],
    DocType.MEDICAL_RESUME: [("RESUME MEDIS", 3.0), ("DIAGNOSA", 1.5), ("DIAGNOSIS", 1.5), ("DOKTER PENANGGUNG JAWAB", 1.5)],
    DocType.HOSPITAL_INVOICE: [("RINCIAN BIAYA PERAWATAN", 2.5), ("RUMAH SAKIT", 1.5), ("RAWAT INAP", 1.5), ("KAMAR PERAWATAN", 1.5)],
    DocType.LAB_RESULT: [("HASIL LABORATORIUM", 3.0), ("HASIL PEMERIKSAAN", 2.0), ("NILAI RUJUKAN", 2.0)],
}
HEALTH_TYPES = {DocType.MEDICAL_RESUME, DocType.HOSPITAL_INVOICE, DocType.LAB_RESULT}
OTHER_BASELINE = 1.5


def keyword_scores(text: str, include_health: bool = False) -> dict[str, float]:
    upper = re.sub(r"\s+", " ", (text or "").upper())
    scores: dict[str, float] = {}
    for doc_type, words in KEYWORDS.items():
        if doc_type in HEALTH_TYPES and not include_health:
            continue
        total = 0.0
        for word, weight in words:
            if len(word) <= 5:
                if re.search(rf"(?<![A-Z0-9]){re.escape(word)}(?![A-Z0-9])", upper):
                    total += weight
            elif word in upper:
                total += weight
            elif len(word) >= 8 and len(upper) >= len(word) and fuzz.partial_ratio(word, upper) >= 90:
                total += weight * 0.8  # tolerate OCR noise in long titles
        scores[str(doc_type)] = total
    return scores


def keyword_probabilities(text: str, include_health: bool = False) -> dict[str, float]:
    scores = keyword_scores(text, include_health)
    scores[DocType.OTHER.value] = OTHER_BASELINE
    peak = max(scores.values())
    exp = {k: math.exp(v - peak) for k, v in scores.items()}
    total = sum(exp.values())
    return {k: v / total for k, v in exp.items()}
