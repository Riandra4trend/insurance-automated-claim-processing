"""Default decision tables, checklists and business settings (seeded as version 1; claims ops edit later).

Python computes raw facts (day counts, match scores, counts); the tables hold every threshold, severity and
outcome so they can change without code. Each rule-set embeds tests that must pass before publishing.
"""
from __future__ import annotations

from typing import Any

from app.rules.jdm import decision_table

S = lambda v: f'"{v}"'  # noqa: E731 - string literal cell


def _rows(inputs: list[tuple[str, str]], outputs: list[tuple[str, str]], specs: list[tuple[dict, dict, str]]) -> list[list[str]]:
    """Build rows from {field: cell} dicts so wide tables stay readable."""
    in_fields = [f for f, _ in inputs]
    out_fields = [f for f, _ in outputs]
    rows = []
    for cond, out, desc in specs:
        unknown = (set(cond) - set(in_fields)) | (set(out) - set(out_fields))
        if unknown:
            raise ValueError(f"unknown columns {unknown}")
        rows.append([cond.get(f, "") for f in in_fields] + [out.get(f, "") for f in out_fields] + [desc])
    return rows


def _check(code: str, status: str, severity: str, hard: bool = False, **extra: str) -> dict[str, str]:
    out = {"code": S(code), "status": S(status), "severity": S(severity), "hard": "true" if hard else "false"}
    out.update({k: S(v) for k, v in extra.items()})
    return out


def _flag(code: str, severity: str, weight: int, critical: bool = False) -> dict[str, str]:
    return {"code": S(code), "severity": S(severity), "weight": str(weight), "critical": "true" if critical else "false"}


# --------------------------------------------------------------------------------------------- SIM class
SIM_IN = [("vehicle.category", "Vehicle category"), ("vehicle.cc", "Engine cc"), ("sim.class", "SIM class")]
SIM_OUT = [("class_ok", "Class valid")]
SIM_CLASS = {
    "description": "Which driving-licence classes may drive which vehicle category (Perpol 5/2021).",
    "jdm": decision_table(
        "SIM class",
        "first",
        SIM_IN,
        SIM_OUT,
        _rows(SIM_IN, SIM_OUT, [
            ({"vehicle.category": '"CAR", "PICKUP"', "sim.class": '"A", "A UMUM", "B1", "B1 UMUM", "B2", "B2 UMUM"'}, {"class_ok": "true"}, "Passenger car / pickup"),
            ({"vehicle.category": '"TRUCK", "BUS"', "sim.class": '"B1", "B1 UMUM", "B2", "B2 UMUM"'}, {"class_ok": "true"}, "Truck / bus"),
            ({"vehicle.category": S("MOTORCYCLE"), "vehicle.cc": "$ == null or $ <= 250", "sim.class": '"C", "CI", "CII"'}, {"class_ok": "true"}, "Motorcycle up to 250cc"),
            ({"vehicle.category": S("MOTORCYCLE"), "vehicle.cc": "(250..500]", "sim.class": '"CI", "CII"'}, {"class_ok": "true"}, "Motorcycle 250-500cc"),
            ({"vehicle.category": S("MOTORCYCLE"), "vehicle.cc": "> 500", "sim.class": S("CII")}, {"class_ok": "true"}, "Motorcycle above 500cc"),
            ({"sim.class": "$ != null"}, {"class_ok": "false"}, "Any other combination"),
        ]),
    ),
    "tests": [
        {"name": "car with A", "input": {"vehicle": {"category": "CAR"}, "sim": {"class": "A"}}, "expect": {"class_ok": True}},
        {"name": "car with C", "input": {"vehicle": {"category": "CAR"}, "sim": {"class": "C"}}, "expect": {"class_ok": False}},
        {"name": "150cc motorcycle with C", "input": {"vehicle": {"category": "MOTORCYCLE", "cc": 150}, "sim": {"class": "C"}}, "expect": {"class_ok": True}},
        {"name": "600cc motorcycle with C", "input": {"vehicle": {"category": "MOTORCYCLE", "cc": 600}, "sim": {"class": "C"}}, "expect": {"class_ok": False}},
        {"name": "unknown class", "input": {"vehicle": {"category": "CAR"}, "sim": {"class": None}}, "expect": {"class_ok": None}},
    ],
}

# --------------------------------------------------------------------------------------------- coverage
COV_IN = [
    ("policy.found", "Policy found"), ("policy.status", "Policy status"), ("policy.days_from_start", "Days since period start"),
    ("policy.days_to_end", "Days to period end"), ("vehicle.on_policy", "Vehicle on policy"), ("policy.coverage_type", "Coverage"),
    ("claim.loss_kind", "Loss kind"), ("claim.peril", "Peril"), ("policy.extensions", "Extensions"), ("claim.type", "Claim type"),
    ("sim.applicable", "SIM applies"), ("sim.days_valid_after_incident", "SIM days valid after incident"),
    ("sim.class_ok", "SIM class OK"), ("notification.days_over_deadline", "Days over notification deadline"),
    ("amounts.tpl_over_limit", "TPL over limit"),
]
COV_OUT = [("code", "Code"), ("status", "Status"), ("severity", "Severity"), ("hard", "Hard fail"), ("extension", "Extension")]
_COVERED = '"COLLISION", "FIRE", "THEFT", "FALLING_OBJECT", "OTHER"'
COVERAGE = {
    "description": "Coverage checks (CL-FR-50): period, vehicle, peril vs coverage/extensions, SIM, notification deadline.",
    "jdm": decision_table("Coverage", "collect", COV_IN, COV_OUT, _rows(COV_IN, COV_OUT, [
        ({"policy.found": "false"}, _check("COV_POLICY_NOT_FOUND", "FAIL", "HIGH"), "Policy number unknown"),
        ({"policy.found": "true", "policy.status": '"CANCELLED", "LAPSED", "SUSPENDED"'}, _check("COV_POLICY_INACTIVE", "FAIL", "CRITICAL", True), "Policy not in force"),
        ({"policy.days_from_start": "< 0"}, _check("COV_OUTSIDE_PERIOD", "FAIL", "CRITICAL", True), "Incident before period start"),
        ({"policy.days_to_end": "< 0"}, _check("COV_OUTSIDE_PERIOD", "FAIL", "CRITICAL", True), "Incident after period end"),
        ({"policy.days_from_start": ">= 0", "policy.days_to_end": ">= 0"}, _check("COV_WITHIN_PERIOD", "PASS", "LOW"), "Within period"),
        ({"vehicle.on_policy": "false"}, _check("COV_VEHICLE_NOT_ON_POLICY", "FAIL", "CRITICAL", True), "Vehicle not insured"),
        ({"vehicle.on_policy": "true"}, _check("COV_VEHICLE_ON_POLICY", "PASS", "LOW"), "Vehicle insured"),
        ({"policy.found": "true", "vehicle.on_policy": "$ == null"}, _check("COV_VEHICLE_UNVERIFIED", "WARN", "MEDIUM"), "Vehicle could not be matched yet"),
        ({"policy.coverage_type": S("TLO"), "claim.loss_kind": S("PARTIAL"), "claim.type": S("MOTOR_OD")}, _check("COV_PARTIAL_UNDER_TLO", "FAIL", "CRITICAL", True), "TLO covers total loss only"),
        ({"policy.found": "true", "claim.peril": S("FLOOD"), "policy.extensions": 'not(contains($, "FLOOD"))'}, _check("COV_EXTENSION_MISSING", "FAIL", "CRITICAL", True, extension="FLOOD"), "Flood needs extension"),
        ({"policy.found": "true", "claim.peril": S("RIOT"), "policy.extensions": 'not(contains($, "RSMDCC"))'}, _check("COV_EXTENSION_MISSING", "FAIL", "CRITICAL", True, extension="RSMDCC"), "Riot needs RSMDCC"),
        ({"policy.found": "true", "claim.peril": S("EARTHQUAKE"), "policy.extensions": 'not(contains($, "EQVET"))'}, _check("COV_EXTENSION_MISSING", "FAIL", "CRITICAL", True, extension="EQVET"), "Earthquake needs EQVET"),
        ({"policy.found": "true", "claim.peril": S("TERRORISM"), "policy.extensions": 'not(contains($, "TS"))'}, _check("COV_EXTENSION_MISSING", "FAIL", "CRITICAL", True, extension="TS"), "Terrorism needs TS"),
        ({"policy.found": "true", "claim.type": S("MOTOR_TPL"), "policy.extensions": 'not(contains($, "TPL"))'}, _check("COV_TPL_NOT_COVERED", "FAIL", "CRITICAL", True), "No TPL extension"),
        ({"policy.found": "true", "claim.peril": _COVERED, "policy.coverage_type": S("COMPREHENSIVE")}, _check("COV_PERIL_COVERED", "PASS", "LOW"), "Comprehensive covers named perils"),
        ({"policy.found": "true", "claim.peril": _COVERED, "policy.coverage_type": S("TLO"), "claim.loss_kind": S("TOTAL")}, _check("COV_PERIL_COVERED", "PASS", "LOW"), "TLO total loss"),
        ({"claim.peril": S("FLOOD"), "policy.extensions": 'contains($, "FLOOD")'}, _check("COV_PERIL_COVERED", "PASS", "LOW"), "Flood extension present"),
        ({"claim.peril": S("RIOT"), "policy.extensions": 'contains($, "RSMDCC")'}, _check("COV_PERIL_COVERED", "PASS", "LOW"), "RSMDCC present"),
        ({"claim.peril": S("EARTHQUAKE"), "policy.extensions": 'contains($, "EQVET")'}, _check("COV_PERIL_COVERED", "PASS", "LOW"), "EQVET present"),
        ({"claim.peril": S("TERRORISM"), "policy.extensions": 'contains($, "TS")'}, _check("COV_PERIL_COVERED", "PASS", "LOW"), "TS present"),
        ({"sim.applicable": "true", "sim.days_valid_after_incident": "< 0"}, _check("COV_SIM_EXPIRED", "FAIL", "CRITICAL", True), "Licence expired at incident"),
        ({"sim.applicable": "true", "sim.days_valid_after_incident": ">= 0"}, _check("COV_SIM_VALID", "PASS", "LOW"), "Licence valid"),
        ({"sim.applicable": "true", "sim.class_ok": "false"}, _check("COV_SIM_WRONG_CLASS", "FAIL", "CRITICAL", True), "Wrong licence class"),
        ({"sim.applicable": "true", "sim.days_valid_after_incident": "$ == null"}, _check("COV_SIM_UNVERIFIED", "WARN", "MEDIUM"), "Licence not readable / not uploaded"),
        ({"notification.days_over_deadline": "> 0"}, _check("COV_LATE_NOTIFICATION", "WARN", "MEDIUM"), "Notified after deadline (insurer discretion)"),
        ({"amounts.tpl_over_limit": "true"}, _check("COV_TPL_LIMIT_EXCEEDED", "WARN", "MEDIUM"), "Claim above TPL limit"),
    ])),
    "tests": [
        {
            "name": "clean comprehensive collision",
            "input": {"policy": {"found": True, "status": "ACTIVE", "days_from_start": 120, "days_to_end": 240, "coverage_type": "COMPREHENSIVE", "extensions": []},
                      "vehicle": {"on_policy": True}, "claim": {"type": "MOTOR_OD", "peril": "COLLISION", "loss_kind": "PARTIAL"},
                      "sim": {"applicable": True, "days_valid_after_incident": 300, "class_ok": True}, "notification": {"days_over_deadline": -3}},
            "expect": [{"code": "COV_WITHIN_PERIOD"}, {"code": "COV_VEHICLE_ON_POLICY"}, {"code": "COV_PERIL_COVERED"}, {"code": "COV_SIM_VALID"}],
            "expect_absent": ["COV_OUTSIDE_PERIOD", "COV_PARTIAL_UNDER_TLO", "COV_LATE_NOTIFICATION", "COV_SIM_EXPIRED"],
        },
        {
            "name": "incident after expiry",
            "input": {"policy": {"found": True, "status": "ACTIVE", "days_from_start": 370, "days_to_end": -5, "coverage_type": "COMPREHENSIVE", "extensions": []},
                      "claim": {"type": "MOTOR_OD", "peril": "COLLISION", "loss_kind": "PARTIAL"}},
            "expect": [{"code": "COV_OUTSIDE_PERIOD", "hard": True}],
            "expect_absent": ["COV_WITHIN_PERIOD"],
        },
        {
            "name": "partial loss under TLO",
            "input": {"policy": {"found": True, "status": "ACTIVE", "days_from_start": 10, "days_to_end": 300, "coverage_type": "TLO", "extensions": []},
                      "claim": {"type": "MOTOR_OD", "peril": "COLLISION", "loss_kind": "PARTIAL"}},
            "expect": [{"code": "COV_PARTIAL_UNDER_TLO", "hard": True}],
        },
        {
            "name": "flood without extension",
            "input": {"policy": {"found": True, "status": "ACTIVE", "days_from_start": 10, "days_to_end": 300, "coverage_type": "COMPREHENSIVE", "extensions": ["RSMDCC"]},
                      "claim": {"type": "MOTOR_OD", "peril": "FLOOD", "loss_kind": "PARTIAL"}},
            "expect": [{"code": "COV_EXTENSION_MISSING", "extension": "FLOOD"}],
            "expect_absent": ["COV_PERIL_COVERED"],
        },
        {
            "name": "expired SIM",
            "input": {"policy": {"found": True, "status": "ACTIVE", "days_from_start": 10, "days_to_end": 300, "coverage_type": "COMPREHENSIVE", "extensions": []},
                      "claim": {"type": "MOTOR_OD", "peril": "COLLISION", "loss_kind": "PARTIAL"}, "sim": {"applicable": True, "days_valid_after_incident": -40}},
            "expect": [{"code": "COV_SIM_EXPIRED", "hard": True}],
        },
        {
            "name": "unknown policy is not a hard fail",
            "input": {"policy": {"found": False}, "claim": {"type": "MOTOR_OD", "peril": "COLLISION", "loss_kind": "PARTIAL"}},
            "expect": [{"code": "COV_POLICY_NOT_FOUND", "hard": False}],
        },
    ],
}

# --------------------------------------------------------------------------------------------- consistency
CON_IN = [
    ("names.ktp_policy", "KTP vs insured name"), ("names.insured_is_company", "Insured is company"),
    ("names.sim_driver", "SIM vs driver name"), ("names.bank_holder_claimant", "Bank holder vs claimant"),
    ("vehicle_ids.plate_stnk_policy", "Plate STNK/policy"), ("vehicle_ids.chassis_stnk_policy", "Chassis STNK/policy"),
    ("vehicle_ids.plate_photo_stnk", "Plate photo/STNK"), ("vehicle_ids.chassis_photo_stnk", "Chassis photo/STNK"),
    ("dates.form_police_diff_days", "Form vs police date (days)"), ("dates.form_claim_diff_days", "Form vs reported date (days)"),
    ("amounts.invoice_estimate_ratio", "Invoice / estimate"), ("location.form_police_similarity", "Location similarity"),
    ("photos.same_vehicle", "Same vehicle in photos"), ("photos.color_matches_stnk", "Colour matches STNK"),
]
CON_OUT = [("code", "Code"), ("status", "Status"), ("severity", "Severity")]


def _c(code: str, status: str, severity: str) -> dict[str, str]:
    return {"code": S(code), "status": S(status), "severity": S(severity)}


CONSISTENCY = {
    "description": "Cross-document consistency (CL-FR-51): names, plate, chassis, dates, amounts, location, photos.",
    "jdm": decision_table("Consistency", "collect", CON_IN, CON_OUT, _rows(CON_IN, CON_OUT, [
        ({"names.ktp_policy": "< 70", "names.insured_is_company": "false"}, _c("NAME_MISMATCH_KTP_POLICY", "FAIL", "HIGH"), ""),
        ({"names.ktp_policy": "[70..85)", "names.insured_is_company": "false"}, _c("NAME_PARTIAL_KTP_POLICY", "WARN", "MEDIUM"), ""),
        ({"names.ktp_policy": ">= 85"}, _c("NAME_MATCH_KTP_POLICY", "PASS", "LOW"), ""),
        ({"names.insured_is_company": "true"}, _c("NAME_INSURED_COMPANY", "INFO", "LOW"), ""),
        ({"names.sim_driver": "< 70"}, _c("NAME_MISMATCH_SIM_DRIVER", "WARN", "MEDIUM"), ""),
        ({"names.sim_driver": ">= 85"}, _c("NAME_MATCH_SIM_DRIVER", "PASS", "LOW"), ""),
        ({"names.bank_holder_claimant": "< 70"}, _c("BANK_HOLDER_MISMATCH", "WARN", "MEDIUM"), ""),
        ({"vehicle_ids.plate_stnk_policy": S("MISMATCH")}, _c("PLATE_MISMATCH_STNK_POLICY", "FAIL", "HIGH"), ""),
        ({"vehicle_ids.plate_stnk_policy": S("MATCH")}, _c("PLATE_MATCH_STNK_POLICY", "PASS", "LOW"), ""),
        ({"vehicle_ids.chassis_stnk_policy": S("MISMATCH")}, _c("CHASSIS_MISMATCH_STNK_POLICY", "FAIL", "HIGH"), ""),
        ({"vehicle_ids.chassis_stnk_policy": S("NEAR")}, _c("CHASSIS_NEAR_STNK_POLICY", "WARN", "LOW"), ""),
        ({"vehicle_ids.chassis_stnk_policy": S("MATCH")}, _c("CHASSIS_MATCH_STNK_POLICY", "PASS", "LOW"), ""),
        ({"vehicle_ids.plate_photo_stnk": S("MISMATCH")}, _c("PLATE_MISMATCH_PHOTO_STNK", "FAIL", "HIGH"), ""),
        ({"vehicle_ids.plate_photo_stnk": S("MATCH")}, _c("PLATE_MATCH_PHOTO_STNK", "PASS", "LOW"), ""),
        ({"vehicle_ids.chassis_photo_stnk": S("MISMATCH")}, _c("CHASSIS_MISMATCH_PHOTO_STNK", "FAIL", "HIGH"), ""),
        ({"vehicle_ids.chassis_photo_stnk": S("NEAR")}, _c("CHASSIS_NEAR_PHOTO_STNK", "WARN", "LOW"), ""),
        ({"vehicle_ids.chassis_photo_stnk": S("MATCH")}, _c("CHASSIS_MATCH_PHOTO_STNK", "PASS", "LOW"), ""),
        ({"dates.form_police_diff_days": "> 7"}, _c("DATE_MISMATCH_FORM_POLICE", "FAIL", "HIGH"), ""),
        ({"dates.form_police_diff_days": "(1..7]"}, _c("DATE_MISMATCH_FORM_POLICE", "WARN", "MEDIUM"), ""),
        ({"dates.form_claim_diff_days": "> 0"}, _c("DATE_MISMATCH_FORM_CLAIM", "WARN", "MEDIUM"), ""),
        ({"amounts.invoice_estimate_ratio": "> 1.3"}, _c("INVOICE_EXCEEDS_ESTIMATE", "FAIL", "HIGH"), ""),
        ({"amounts.invoice_estimate_ratio": "(1.1..1.3]"}, _c("INVOICE_EXCEEDS_ESTIMATE", "WARN", "MEDIUM"), ""),
        ({"location.form_police_similarity": "< 50"}, _c("LOCATION_MISMATCH_FORM_POLICE", "WARN", "MEDIUM"), ""),
        ({"photos.same_vehicle": "false"}, _c("VEHICLE_INCONSISTENT_ACROSS_PHOTOS", "FAIL", "HIGH"), ""),
        ({"photos.color_matches_stnk": "false"}, _c("COLOR_MISMATCH_PHOTO_STNK", "WARN", "MEDIUM"), ""),
    ])),
    "tests": [
        {"name": "all consistent", "input": {"names": {"ktp_policy": 100, "insured_is_company": False, "sim_driver": 95},
                                             "vehicle_ids": {"plate_stnk_policy": "MATCH", "chassis_stnk_policy": "MATCH", "plate_photo_stnk": "MATCH"},
                                             "photos": {"same_vehicle": True, "color_matches_stnk": True}},
         "expect": [{"code": "NAME_MATCH_KTP_POLICY"}, {"code": "PLATE_MATCH_STNK_POLICY"}, {"code": "CHASSIS_MATCH_STNK_POLICY"}],
         "expect_absent": ["NAME_MISMATCH_KTP_POLICY", "VEHICLE_INCONSISTENT_ACROSS_PHOTOS"]},
        {"name": "plate mismatch and invoice inflated", "input": {"vehicle_ids": {"plate_photo_stnk": "MISMATCH"}, "amounts": {"invoice_estimate_ratio": 1.4}},
         "expect": [{"code": "PLATE_MISMATCH_PHOTO_STNK", "status": "FAIL"}, {"code": "INVOICE_EXCEEDS_ESTIMATE", "status": "FAIL"}]},
        {"name": "company insured skips KTP name check", "input": {"names": {"ktp_policy": 20, "insured_is_company": True}},
         "expect": [{"code": "NAME_INSURED_COMPANY"}], "expect_absent": ["NAME_MISMATCH_KTP_POLICY"]},
        {"name": "missing data raises nothing", "input": {}, "expect": []},
    ],
}

# --------------------------------------------------------------------------------------------- integrity flags
INT_IN = [
    ("integrity.photo_days_before_incident", "Photo days before incident"), ("integrity.photo_days_after_incident", "Photo days after incident"),
    ("integrity.gps_max_km", "Scene photo distance (km)"), ("integrity.editing_software_count", "Photos with editing software"),
    ("integrity.reused_photo_count", "Photos reused from other claims"), ("integrity.duplicate_claim_docs_other_claims", "Claim documents reused"),
]
FLAG_OUT = [("code", "Code"), ("severity", "Severity"), ("weight", "Score weight"), ("critical", "Critical")]
INTEGRITY = {
    "description": "Evidence integrity flags (CL-FR-40/41): metadata vs incident, editing traces, reuse across claims.",
    "jdm": decision_table("Integrity", "collect", INT_IN, FLAG_OUT, _rows(INT_IN, FLAG_OUT, [
        ({"integrity.photo_days_before_incident": "> 1"}, _flag("META_PHOTO_PREDATES_INCIDENT", "HIGH", 30), ""),
        ({"integrity.photo_days_after_incident": "> 30"}, _flag("META_PHOTO_LONG_AFTER_INCIDENT", "LOW", 5), ""),
        ({"integrity.gps_max_km": "> 25"}, _flag("META_GPS_FAR_FROM_INCIDENT", "MEDIUM", 15), ""),
        ({"integrity.editing_software_count": "> 0"}, _flag("META_EDITING_SOFTWARE", "HIGH", 25), ""),
        ({"integrity.reused_photo_count": "> 0"}, _flag("PHOTO_REUSED_OTHER_CLAIM", "CRITICAL", 60, True), ""),
        ({"integrity.duplicate_claim_docs_other_claims": "> 0"}, _flag("DOC_REUSED_OTHER_CLAIM", "HIGH", 40, True), ""),
    ])),
    "tests": [
        {"name": "reused photo is critical", "input": {"integrity": {"reused_photo_count": 1}}, "expect": [{"code": "PHOTO_REUSED_OTHER_CLAIM", "critical": True}]},
        {"name": "same-day photo is fine", "input": {"integrity": {"photo_days_before_incident": 0, "photo_days_after_incident": 1}}, "expect": []},
    ],
}

# --------------------------------------------------------------------------------------------- red flags
RF_IN = [
    ("policy.days_since_inception", "Days since inception"), ("policy.is_renewal", "Renewal"),
    ("policy.days_since_si_increase", "Days since SI increase"), ("history.claims_12m", "Claims in 12 months"),
    ("policy.days_to_end", "Days to expiry"), ("notification.calendar_days", "Reporting delay (days)"),
    ("shared.bank_unrelated", "Unrelated claimants sharing bank account"), ("shared.phone_unrelated", "Unrelated claimants sharing phone"),
    ("extraction.nik_invalid", "NIK invalid"), ("anomaly.score", "Peer anomaly score"), ("links.linked_claims", "Linked claims"),
    ("model.fraud_probability", "Supervised model probability"),
]
RED_FLAGS = {
    "description": "Red-flag rules (CL-FR-60). Flags route to investigation via the fraud score; they never decline (CL-FR-64).",
    "jdm": decision_table("Red flags", "collect", RF_IN, FLAG_OUT, _rows(RF_IN, FLAG_OUT, [
        ({"policy.days_since_inception": "[0..30]", "policy.is_renewal": "false"}, _flag("RF_EARLY_CLAIM_INCEPTION", "MEDIUM", 20), "Within 30 days of inception"),
        ({"policy.days_since_si_increase": "[0..30]"}, _flag("RF_EARLY_CLAIM_SI_INCREASE", "HIGH", 25), "Within 30 days of SI increase"),
        ({"history.claims_12m": ">= 2"}, _flag("RF_FREQUENT_CLAIMS", "MEDIUM", 15), ">= 2 prior claims in 12 months"),
        ({"policy.days_to_end": "[0..14]"}, _flag("RF_NEAR_EXPIRY", "LOW", 10), "Shortly before expiry"),
        ({"notification.calendar_days": "> 14"}, _flag("RF_LATE_REPORTING", "MEDIUM", 10), "Late reporting"),
        ({"shared.bank_unrelated": ">= 1"}, _flag("RF_SHARED_BANK_ACCOUNT", "HIGH", 35), "Shared bank account"),
        ({"shared.phone_unrelated": ">= 1"}, _flag("RF_SHARED_PHONE", "MEDIUM", 20), "Shared phone"),
        ({"extraction.nik_invalid": "true"}, _flag("RF_INVALID_NIK", "HIGH", 20), "Structurally invalid NIK"),
        ({"anomaly.score": ">= 0.9"}, _flag("ANOMALY_AMOUNT_VS_PEERS", "MEDIUM", 15), "P1 peer anomaly"),
        ({"links.linked_claims": ">= 3"}, _flag("LINK_RING_SUSPECTED", "HIGH", 30), "P1 link analysis"),
        ({"model.fraud_probability": ">= 0.7"}, _flag("MODEL_FRAUD_SCORE_HIGH", "HIGH", 35), "P1 supervised model (SIU outcomes)"),
    ])),
    "tests": [
        {"name": "early claim on new policy", "input": {"policy": {"days_since_inception": 12, "is_renewal": False, "days_to_end": 350}}, "expect": [{"code": "RF_EARLY_CLAIM_INCEPTION"}]},
        {"name": "renewal is not early", "input": {"policy": {"days_since_inception": 12, "is_renewal": True}}, "expect": [], "expect_absent": ["RF_EARLY_CLAIM_INCEPTION"]},
        {"name": "shared bank", "input": {"shared": {"bank_unrelated": 2}}, "expect": [{"code": "RF_SHARED_BANK_ACCOUNT", "weight": 35}]},
        {"name": "model score", "input": {"model": {"fraud_probability": 0.82}}, "expect": [{"code": "MODEL_FRAUD_SCORE_HIGH"}]},
    ],
}

# --------------------------------------------------------------------------------------------- damage severity
SEV_IN = [("damage_type", "Damage type"), ("part_group", "Part group"), ("area_ratio", "Damaged share of part")]
SEV_OUT = [("severity", "Severity"), ("action", "Repair action")]


def _sev(sev: str, act: str) -> dict[str, str]:
    return {"severity": S(sev), "action": S(act)}


SEVERITY = {
    "description": "Severity per damaged part -> repair action (CL-FR-32): minor -> repaint, moderate -> repair, severe -> replace.",
    "jdm": decision_table("Severity", "first", SEV_IN, SEV_OUT, _rows(SEV_IN, SEV_OUT, [
        ({"damage_type": S("SHATTERED_GLASS")}, _sev("SEVERE", "REPLACE"), ""),
        ({"damage_type": S("BROKEN_LAMP")}, _sev("SEVERE", "REPLACE"), ""),
        ({"damage_type": S("CRACK"), "part_group": '"GLASS", "LAMP"'}, _sev("SEVERE", "REPLACE"), "Cracked glass / lamps are replaced"),
        ({"damage_type": S("TEAR")}, _sev("SEVERE", "REPLACE"), ""),
        ({"damage_type": S("CRACK"), "area_ratio": ">= 0.15"}, _sev("SEVERE", "REPLACE"), ""),
        ({"damage_type": S("CRACK")}, _sev("MODERATE", "REPAIR"), ""),
        ({"damage_type": S("DENT"), "area_ratio": ">= 0.30"}, _sev("SEVERE", "REPLACE"), ""),
        ({"damage_type": S("DENT"), "area_ratio": ">= 0.08"}, _sev("MODERATE", "REPAIR"), ""),
        ({"damage_type": S("DENT")}, _sev("MINOR", "REPAINT"), ""),
        ({"damage_type": S("SCRATCH"), "area_ratio": ">= 0.35"}, _sev("MODERATE", "REPAIR"), ""),
        ({"damage_type": S("SCRATCH")}, _sev("MINOR", "REPAINT"), ""),
        ({}, _sev("MODERATE", "REPAIR"), "Default"),
    ])),
    "tests": [
        {"name": "small scratch", "input": {"damage_type": "SCRATCH", "part_group": "PANEL", "area_ratio": 0.05}, "expect": {"severity": "MINOR", "action": "REPAINT"}},
        {"name": "big dent", "input": {"damage_type": "DENT", "part_group": "PANEL", "area_ratio": 0.4}, "expect": {"severity": "SEVERE", "action": "REPLACE"}},
        {"name": "medium dent", "input": {"damage_type": "DENT", "part_group": "BUMPER", "area_ratio": 0.12}, "expect": {"severity": "MODERATE", "action": "REPAIR"}},
        {"name": "broken lamp", "input": {"damage_type": "BROKEN_LAMP", "part_group": "LAMP", "area_ratio": 0.2}, "expect": {"severity": "SEVERE", "action": "REPLACE"}},
    ],
}

# --------------------------------------------------------------------------------------------- deductible
DED_IN = [("claim.type", "Claim type"), ("claim.loss_kind", "Loss kind"), ("claim.peril", "Peril")]
DED_OUT = [("fixed", "Fixed (IDR)"), ("pct", "Share of loss"), ("min", "Minimum (IDR)")]
DEDUCTIBLE = {
    "description": "Default deductibles (risiko sendiri) when the policy does not state its own (CL-FR-52).",
    "jdm": decision_table("Deductible", "first", DED_IN, DED_OUT, _rows(DED_IN, DED_OUT, [
        ({"claim.type": S("MOTOR_TPL")}, {"fixed": "0", "pct": "0", "min": "0"}, "No deductible on TPL"),
        ({"claim.peril": '"FLOOD", "EARTHQUAKE", "RIOT", "TERRORISM"'}, {"fixed": "0", "pct": "0.1", "min": "500000"}, "Extension perils: 10% of loss, min Rp500k"),
        ({"claim.loss_kind": S("TOTAL")}, {"fixed": "0", "pct": "0.05", "min": "0"}, "Total loss: 5% of loss"),
        ({}, {"fixed": "300000", "pct": "0", "min": "0"}, "Partial loss: Rp300k per event"),
    ])),
    "tests": [
        {"name": "partial collision", "input": {"claim": {"type": "MOTOR_OD", "loss_kind": "PARTIAL", "peril": "COLLISION"}}, "expect": {"fixed": 300000}},
        {"name": "flood", "input": {"claim": {"type": "MOTOR_OD", "loss_kind": "PARTIAL", "peril": "FLOOD"}}, "expect": {"pct": 0.1, "min": 500000}},
    ],
}

# --------------------------------------------------------------------------------------------- recommendation
REC_IN = [
    ("coverage.hard_fail", "Hard coverage failure"), ("fraud.critical_flags", "Critical flags"), ("fraud.score", "Fraud score"),
    ("policy.found", "Policy found"), ("completeness.missing_required", "Missing required documents"),
    ("completeness.needs_retake", "Retakes needed"), ("extraction.missing_key_fields", "Missing key fields"),
    ("checks.fail_count", "Failed checks"), ("damage.confidence", "Damage confidence"), ("checks.warn_count", "Warnings"),
    ("extraction.min_key_confidence", "Lowest key-field confidence"), ("amounts.net_high", "Net payable (high)"),
]
REC_OUT = [("status", "Recommendation"), ("next_step", "Next step")]


def _r(status: str, step: str) -> dict[str, str]:
    return {"status": S(status), "next_step": S(step)}


RECOMMENDATION = {
    "description": "Recommendation from rules and scores (CL-FR-70). First matching row wins; Gemini only explains.",
    "jdm": decision_table("Recommendation", "first", REC_IN, REC_OUT, _rows(REC_IN, REC_OUT, [
        ({"coverage.hard_fail": "true"}, _r("LIKELY_NOT_COVERED", "SUPERVISOR_REVIEW_DECLINE"), "Hard coverage failure"),
        ({"fraud.critical_flags": "> 0"}, _r("REFER_TO_INVESTIGATION", "REFER_SIU"), "Critical integrity flag"),
        ({"fraud.score": ">= 60"}, _r("REFER_TO_INVESTIGATION", "REFER_SIU"), "Fraud score at referral threshold"),
        ({"policy.found": "false"}, _r("REQUEST_MORE_INFO", "VERIFY_POLICY_NUMBER"), ""),
        ({"completeness.missing_required": "> 0"}, _r("REQUEST_MORE_INFO", "REQUEST_MISSING_DOCS"), ""),
        ({"completeness.needs_retake": "> 0"}, _r("REQUEST_MORE_INFO", "REQUEST_RETAKE"), ""),
        ({"extraction.missing_key_fields": "> 0"}, _r("REQUIRES_REVIEW", "COMPLETE_KEY_FIELDS"), ""),
        ({"checks.fail_count": "> 0"}, _r("REQUIRES_REVIEW", "RESOLVE_FAILED_CHECKS"), ""),
        ({"damage.confidence": "$ == null or $ < 0.6"}, _r("REQUIRES_REVIEW", "ASSIGN_SURVEYOR"), "Low damage confidence -> surveyor"),
        ({"checks.warn_count": "> 0"}, _r("REQUIRES_REVIEW", "REVIEW_WARNINGS"), ""),
        ({"extraction.min_key_confidence": "$ == null or $ < 0.85"}, _r("REQUIRES_REVIEW", "VERIFY_LOW_CONFIDENCE_FIELDS"), ""),
        ({"fraud.score": ">= 30"}, _r("REQUIRES_REVIEW", "REVIEW_RISK_SIGNALS"), ""),
        ({"amounts.net_high": "$ == null or $ > 10000000"}, _r("REQUIRES_REVIEW", "STANDARD_REVIEW"), "Fast-track limit Rp10M"),
        ({}, _r("FAST_TRACK_APPROVE", "CONFIRM_AND_APPROVE"), "Clean, low value"),
    ])),
    "tests": [
        {"name": "clean low value", "input": {"coverage": {"hard_fail": False}, "fraud": {"critical_flags": 0, "score": 5}, "policy": {"found": True},
                                               "completeness": {"missing_required": 0, "needs_retake": 0}, "extraction": {"missing_key_fields": 0, "min_key_confidence": 0.95},
                                               "checks": {"fail_count": 0, "warn_count": 0}, "damage": {"confidence": 0.9}, "amounts": {"net_high": 4000000}},
         "expect": {"status": "FAST_TRACK_APPROVE"}},
        {"name": "coverage beats fraud", "input": {"coverage": {"hard_fail": True}, "fraud": {"critical_flags": 2, "score": 90}}, "expect": {"status": "LIKELY_NOT_COVERED"}},
        {"name": "fraud referral", "input": {"coverage": {"hard_fail": False}, "fraud": {"critical_flags": 0, "score": 75}}, "expect": {"status": "REFER_TO_INVESTIGATION"}},
        {"name": "missing documents", "input": {"coverage": {"hard_fail": False}, "fraud": {"critical_flags": 0, "score": 0}, "policy": {"found": True}, "completeness": {"missing_required": 2}},
         "expect": {"status": "REQUEST_MORE_INFO", "next_step": "REQUEST_MISSING_DOCS"}},
        {"name": "warnings need review", "input": {"coverage": {"hard_fail": False}, "fraud": {"critical_flags": 0, "score": 0}, "policy": {"found": True},
                                                   "completeness": {"missing_required": 0, "needs_retake": 0}, "extraction": {"missing_key_fields": 0, "min_key_confidence": 0.95},
                                                   "checks": {"fail_count": 0, "warn_count": 1}, "damage": {"confidence": 0.9}, "amounts": {"net_high": 4000000}},
         "expect": {"status": "REQUIRES_REVIEW", "next_step": "REVIEW_WARNINGS"}},
    ],
}

# --------------------------------------------------------------------------------------------- routing
ROUTE_IN = [("recommendation.status", "Recommendation"), ("amounts.net_high", "Net payable (high)"), ("fraud.score", "Fraud score")]
ROUTE_OUT = [("queue", "Queue"), ("sla_hours", "SLA hours"), ("priority_boost", "Priority boost")]
ROUTING = {
    "description": "Queue, SLA and priority (CL-FR-72/82). Collect: the first row giving queue/SLA wins; boosts add up.",
    "jdm": decision_table("Routing", "collect", ROUTE_IN, ROUTE_OUT, _rows(ROUTE_IN, ROUTE_OUT, [
        ({"recommendation.status": S("FAST_TRACK_APPROVE")}, {"queue": S("FAST_TRACK"), "sla_hours": "8", "priority_boost": "0"}, ""),
        ({"recommendation.status": S("REQUIRES_REVIEW")}, {"queue": S("STANDARD"), "sla_hours": "24", "priority_boost": "0"}, ""),
        ({"recommendation.status": S("REQUEST_MORE_INFO")}, {"queue": S("CUSTOMER_FOLLOW_UP"), "sla_hours": "8", "priority_boost": "0"}, ""),
        ({"recommendation.status": S("REFER_TO_INVESTIGATION")}, {"queue": S("SIU_REFERRAL"), "sla_hours": "48", "priority_boost": "15"}, ""),
        ({"recommendation.status": S("LIKELY_NOT_COVERED")}, {"queue": S("COVERAGE_REVIEW"), "sla_hours": "24", "priority_boost": "5"}, ""),
        ({"amounts.net_high": "> 100000000"}, {"queue": "null", "sla_hours": "null", "priority_boost": "20"}, "High value"),
        ({"fraud.score": ">= 60"}, {"queue": "null", "sla_hours": "null", "priority_boost": "25"}, "High risk"),
    ])),
    "tests": [
        {"name": "fast track", "input": {"recommendation": {"status": "FAST_TRACK_APPROVE"}, "amounts": {"net_high": 3000000}, "fraud": {"score": 0}},
         "expect": [{"queue": "FAST_TRACK", "sla_hours": 8}]},
    ],
}

RULE_DEFAULTS: dict[str, dict[str, Any]] = {
    "sim_class": SIM_CLASS,
    "coverage": COVERAGE,
    "consistency": CONSISTENCY,
    "integrity": INTEGRITY,
    "red_flags": RED_FLAGS,
    "severity": SEVERITY,
    "deductible": DEDUCTIBLE,
    "recommendation": RECOMMENDATION,
    "routing": ROUTING,
}

# --------------------------------------------------------------------------------------------- checklists
def _item(key: str, doc_type: str, required: bool = True, blocking: bool | None = None, slot: str | None = None,
          min_count: int = 1, required_if: str | None = None) -> dict[str, Any]:
    return {
        "key": key,
        "doc_type": doc_type,
        "slot": slot,
        "required": required,
        "blocking": required if blocking is None else blocking,
        "min_count": min_count,
        "required_if": required_if,  # ZEN expression over claim facts; when false the item becomes optional
    }


_CORNERS = [_item(f"PHOTO_{s}", "DAMAGE_PHOTO", True, False, slot=s) for s in ("FRONT_LEFT", "FRONT_RIGHT", "REAR_LEFT", "REAR_RIGHT")]
CHECKLIST_DEFAULTS: dict[str, dict[str, Any]] = {
    "MOTOR_OD": {"items": [
        _item("KTP", "KTP"),
        _item("SIM", "SIM"),
        _item("STNK", "STNK"),
        _item("CLAIM_FORM", "CLAIM_FORM"),
        _item("POLICE_REPORT", "POLICE_REPORT", required=False, required_if='claim.third_party == true or claim.peril == "THEFT" or claim.peril == "RIOT"'),
        *_CORNERS,
        _item("PHOTO_DAMAGE_CLOSEUP", "DAMAGE_PHOTO", True, True, slot="DAMAGE_CLOSEUP"),
        _item("PHOTO_PLATE", "DAMAGE_PHOTO", True, False, slot="PLATE"),
        _item("PHOTO_ODOMETER", "DAMAGE_PHOTO", True, False, slot="ODOMETER"),
        _item("PHOTO_CHASSIS", "DAMAGE_PHOTO", True, False, slot="CHASSIS"),
        _item("REPAIR_ESTIMATE", "REPAIR_ESTIMATE", required=False),
        _item("INVOICE", "INVOICE", required=False),
        _item("KWITANSI", "KWITANSI", required=False),
        _item("BANK_BOOK", "BANK_BOOK", required=False),
        _item("POLICY_SCHEDULE", "POLICY_SCHEDULE", required=False),
        _item("PHOTO_SCENE", "SCENE_PHOTO", required=False, slot="SCENE"),
    ]},
    "MOTOR_TL": {"items": [
        _item("KTP", "KTP"),
        _item("SIM", "SIM", required=False, required_if='claim.peril != "THEFT"'),
        _item("STNK", "STNK"),
        _item("CLAIM_FORM", "CLAIM_FORM"),
        _item("POLICE_REPORT", "POLICE_REPORT"),
        _item("BANK_BOOK", "BANK_BOOK"),
        _item("KWITANSI", "KWITANSI"),
        _item("PHOTO_DAMAGE_CLOSEUP", "DAMAGE_PHOTO", required=False, slot="DAMAGE_CLOSEUP", required_if='claim.peril != "THEFT"'),
        *[dict(i, required=False, blocking=False) for i in _CORNERS],
        _item("PHOTO_SCENE", "SCENE_PHOTO", required=False, slot="SCENE"),
        _item("POLICY_SCHEDULE", "POLICY_SCHEDULE", required=False),
    ]},
    "MOTOR_TPL": {"items": [
        _item("KTP", "KTP"),
        _item("SIM", "SIM"),
        _item("STNK", "STNK"),
        _item("CLAIM_FORM", "CLAIM_FORM"),
        _item("POLICE_REPORT", "POLICE_REPORT"),
        _item("REPAIR_ESTIMATE", "REPAIR_ESTIMATE"),
        _item("PHOTO_DAMAGE_CLOSEUP", "DAMAGE_PHOTO", True, True, slot="DAMAGE_CLOSEUP"),
        _item("KWITANSI", "KWITANSI", required=False),
        _item("BANK_BOOK", "BANK_BOOK", required=False),
        _item("PHOTO_SCENE", "SCENE_PHOTO", required=False, slot="SCENE"),
    ]},
    "HEALTH": {"items": [
        _item("KTP", "KTP"),
        _item("MEDICAL_RESUME", "MEDICAL_RESUME"),
        _item("HOSPITAL_INVOICE", "HOSPITAL_INVOICE"),
        _item("LAB_RESULT", "LAB_RESULT", required=False),
        _item("BANK_BOOK", "BANK_BOOK", required=False),
    ]},
}

# --------------------------------------------------------------------------------------------- settings
SETTINGS_DEFAULTS: dict[str, dict[str, Any]] = {
    "authority": {
        "description": "Approval authority by role (IDR). null = unlimited. Users may carry a lower personal limit.",
        "limits": {"officer": 25_000_000, "supervisor": 100_000_000, "committee": None},
        "decline_requires_role": "supervisor",
    },
    "business": {
        "notification_deadline_working_days": 5,
        # National holidays & cuti bersama — confirm against the official SKB each year.
        "holidays": [
            "2026-01-01", "2026-01-16", "2026-02-17", "2026-03-19", "2026-03-20", "2026-03-21", "2026-03-23",
            "2026-04-03", "2026-05-01", "2026-05-14", "2026-05-27", "2026-05-31", "2026-06-01", "2026-06-16",
            "2026-08-17", "2026-08-25", "2026-12-25",
        ],
        "total_loss_threshold": 0.75,
        "surveyor_confidence_threshold": 0.6,
        "surveyor_value_threshold": 50_000_000,
        "photo_reuse_max_hamming": 8,
        "doc_reuse_max_hamming": 4,
        "doc_reuse_min_text_similarity": 95,
        "embedding_reuse_min_cosine": 0.97,
        "scene_gps_check": True,
        "accepted_tax_rates": [0.11, 0.12],
        "arithmetic_tolerance_idr": 1000,
        "arithmetic_tolerance_pct": 0.005,
        "near_expiry_days": 14,
        "key_field_min_confidence": 0.85,
        "sla_breach_escalation": True,
    },
}
