"""Document schemas: which fields each document type yields, how they are normalised, which are key fields.

Key fields carry the PRD accuracy target (policy no., NIK, plate, chassis no., dates, amounts).
KTP religion, marital status and occupation are deliberately NOT extracted (data minimisation, UU PDP).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FieldSpec:
    name: str
    kind: str
    key: bool = False
    description: str = ""


def F(name: str, kind: str, key: bool = False, description: str = "") -> FieldSpec:  # noqa: N802
    return FieldSpec(name, kind, key, description)


_WORKSHOP_DOC = [
    F("document_number", "text", description="estimate / invoice number"),
    F("document_date", "date", key=True),
    F("workshop_name", "text", description="workshop (bengkel) name"),
    F("plate", "plate", description="vehicle plate if printed"),
    F("line_items", "line_items", description="rows: description, qty, unit price, line total"),
    F("subtotal", "money", key=True),
    F("discount", "money"),
    F("tax", "money", description="PPN / VAT amount"),
    F("total", "money", key=True, description="grand total"),
]

SPECS: dict[str, list[FieldSpec]] = {
    "KTP": [
        F("nik", "nik", True, "16-digit NIK"),
        F("name", "name", True),
        F("birth_place", "text"),
        F("birth_date", "birth_date", True),
        F("gender", "gender", description="LAKI-LAKI or PEREMPUAN"),
        F("address", "text"),
        F("rt_rw", "text"),
        F("village", "text", description="Kel/Desa"),
        F("district", "text", description="Kecamatan"),
        F("city", "text"),
        F("province", "text"),
        F("valid_until", "date_or_lifetime"),
    ],
    "SIM": [
        F("sim_number", "sim_number"),
        F("name", "name", True),
        F("sim_class", "sim_class", True, "A, A UMUM, B1, B2, C, CI, CII, D"),
        F("expiry_date", "date", True, "valid until"),
        F("birth_date", "birth_date"),
    ],
    "STNK": [
        F("plate", "plate", True, "nomor registrasi / nomor polisi"),
        F("owner_name", "name"),
        F("make", "text", description="merk"),
        F("model", "text", description="type"),
        F("vehicle_kind", "text", description="jenis / model (e.g. MB. PENUMPANG, SEPEDA MOTOR)"),
        F("year", "year"),
        F("cc", "cc", description="isi silinder"),
        F("chassis_number", "chassis", True, "nomor rangka / NIK kendaraan"),
        F("engine_number", "engine"),
        F("color", "color", description="vehicle colour (not the plate colour WARNA TNKB)"),
        F("valid_until", "date"),
    ],
    "POLICY_SCHEDULE": [
        F("policy_number", "policy_number", True),
        F("insured_name", "name"),
        F("period_start", "date", True),
        F("period_end", "date", True),
        F("coverage_type", "coverage_type", description="COMPREHENSIVE or TLO"),
        F("sum_insured", "money", True),
        F("deductible", "money"),
        F("extensions", "extensions", description="flood, riot (RSMDCC), earthquake (EQVET), terrorism (TS), TPL, PA"),
        F("plate", "plate", True),
        F("chassis_number", "chassis", True),
    ],
    "CLAIM_FORM": [
        F("policy_number", "policy_number", True),
        F("claimant_name", "name"),
        F("plate", "plate", True),
        F("incident_date", "date", True),
        F("incident_time", "time"),
        F("location", "text"),
        F("driver_name", "name"),
        F("narrative", "text", description="chronology of the incident"),
        F("phone", "phone"),
    ],
    "POLICE_REPORT": [
        F("report_number", "text"),
        F("report_date", "date", True),
        F("incident_date", "date", True),
        F("location", "text"),
        F("reporter_name", "name"),
    ],
    "REPAIR_ESTIMATE": list(_WORKSHOP_DOC),
    "INVOICE": list(_WORKSHOP_DOC),
    "KWITANSI": [
        F("document_number", "text"),
        F("received_from", "name"),
        F("amount", "money", True),
        F("amount_in_words", "text", description="terbilang"),
        F("purpose", "text"),
        F("document_date", "date", True),
    ],
    "BANK_BOOK": [
        F("bank_name", "bank_name"),
        F("account_number", "account_number", True),
        F("account_holder", "name"),
    ],
}


def spec_for(doc_type: str) -> list[FieldSpec]:
    return SPECS.get(doc_type, [])


def key_fields(doc_type: str) -> set[str]:
    return {f.name for f in spec_for(doc_type) if f.key}
