"""Claim lifecycle: create (portal / officer-assisted / API), update, submit, withdraw; parties with encrypted PII."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core_system.client import normalize_policy_number
from app.db import utcnow
from app.enums import (
    ACTIVE_FILE_STATUSES,
    FINAL_CLAIM_STATUSES,
    Channel,
    ClaimStatus,
    ClaimType,
    DataClass,
    Peril,
    Role,
)
from app.models import Claim, Party, UploadedFile, User
from app.normalize.names import is_company
from app.normalize.nik import clean_nik
from app.normalize.text import normalize_address
from app.security.auth import Principal
from app.security.crypto import digits_only, get_crypto
from app.services.audit import audit
from app.services.claim_state import set_status
from app.services.errors import Conflict, Forbidden, Invalid, NotFound
from app.services.numbering import next_claim_number

EDITABLE_STATUSES = {ClaimStatus.DRAFT, ClaimStatus.AWAITING_DOCUMENTS, ClaimStatus.INFO_REQUESTED}
CLAIM_FIELDS = ("policy_number", "incident_date", "incident_time", "incident_location", "incident_lat", "incident_lon",
                "incident_region", "peril", "narrative", "third_party_involved", "driver_name", "workshop_name")


def today_local() -> date:
    from datetime import datetime

    return datetime.now(ZoneInfo(get_settings().timezone)).date()


def upsert_party(db: Session, data: dict[str, Any], existing: Party | None = None) -> Party:
    crypto = get_crypto()
    party = existing or Party(name=data.get("name") or "")
    if data.get("name"):
        party.name = data["name"].strip()
        party.kind = "COMPANY" if is_company(party.name) else "PERSON"
    if data.get("nik"):
        nik = clean_nik(data["nik"])
        party.nik, party.nik_hash = nik, crypto.blind_index(nik, "nik")
    if data.get("phone"):
        phone = digits_only(data["phone"])
        phone = "0" + phone[2:] if phone.startswith("62") else phone
        party.phone, party.phone_hash = phone, crypto.blind_index(phone, "phone")
    if data.get("email"):
        party.email = data["email"].strip().lower()
    if data.get("address"):
        party.address = data["address"].strip()
        party.address_key = crypto.blind_index(normalize_address(data["address"]), "address")
    if data.get("birth_date"):
        party.birth_date = data["birth_date"] if isinstance(data["birth_date"], date) else date.fromisoformat(str(data["birth_date"]))
    if data.get("bank_account"):
        acct = digits_only(data["bank_account"])
        party.bank_account, party.bank_account_hash = acct, crypto.blind_index(acct, "bank")
    for key in ("bank_name", "bank_account_holder"):
        if data.get(key):
            setattr(party, key, data[key].strip())
    if existing is None:
        db.add(party)
    db.flush()
    return party


def _validate_claim_fields(data: dict[str, Any], claim_type: str | None = None) -> None:
    s = get_settings()
    if claim_type is not None:
        valid = {t.value for t in ClaimType} - (set() if s.health_claims_enabled else {ClaimType.HEALTH.value})
        if claim_type not in valid:
            raise Invalid("INVALID_CLAIM_TYPE", f"Unsupported claim type {claim_type}", f"Jenis klaim {claim_type} tidak didukung")
    incident = data.get("incident_date")
    if incident is not None:
        if isinstance(incident, str):
            incident = date.fromisoformat(incident)
            data["incident_date"] = incident
        if incident > today_local():
            raise Invalid("INCIDENT_IN_FUTURE", "The incident date cannot be in the future", "Tanggal kejadian tidak boleh di masa depan")
        if incident < today_local() - timedelta(days=5 * 365):
            raise Invalid("INCIDENT_TOO_OLD", "The incident date is more than 5 years ago", "Tanggal kejadian lebih dari 5 tahun lalu")
    if data.get("peril") is not None and data["peril"] not in {p.value for p in Peril}:
        raise Invalid("INVALID_PERIL", "Unknown peril", "Jenis risiko tidak dikenal")
    for key in ("incident_lat", "incident_lon"):
        v = data.get(key)
        if v is not None and not (-180 <= float(v) <= 180):
            raise Invalid("INVALID_COORDINATE", f"{key} out of range")
    if data.get("incident_time"):
        from app.normalize.dates import parse_time

        t = parse_time(data["incident_time"])
        if t is None:
            raise Invalid("INVALID_TIME", "Incident time must be HH:MM", "Waktu kejadian harus HH:MM")
        data["incident_time"] = t
    if data.get("policy_number"):
        data["policy_number"] = normalize_policy_number(data["policy_number"])


def create_claim(db: Session, principal: Principal, payload: dict[str, Any]) -> Claim:
    data = dict(payload)
    claim_type = data.pop("claim_type")
    claimant_data = data.pop("claimant", None) or {}
    data_class = data.pop("data_class", None) or DataClass.REAL
    _validate_claim_fields(data, claim_type)
    s = get_settings()
    if data_class != DataClass.REAL and (s.is_production or not principal.has(Role.ADMIN, Role.OFFICER)):
        raise Forbidden("DATA_CLASS_NOT_ALLOWED", "Only staff may create synthetic / de-identified claims outside production")

    if principal.has(Role.POLICYHOLDER) and not principal.is_staff:
        channel = Channel.PORTAL
        owner_id = principal.user_id
        user = db.get(User, principal.user_id)
        party = db.get(Party, user.party_id) if user and user.party_id else None
        party = upsert_party(db, claimant_data, party) if (claimant_data or party is None) else party
        if user is not None and user.party_id is None:
            user.party_id = party.id
    elif principal.has(Role.INTEGRATION):
        channel = Channel(data.pop("channel", Channel.API)) if data.get("channel") in {c.value for c in Channel} else Channel.API
        owner_id = None
        party = upsert_party(db, claimant_data)
    else:
        channel = Channel.OFFICER
        owner_id = data.pop("owner_user_id", None)
        owner = db.get(User, owner_id) if owner_id else None
        if owner_id and (owner is None or Role.POLICYHOLDER not in (owner.roles or [])):
            raise Invalid("OWNER_NOT_FOUND", "The claim owner must be a registered policyholder", "Pemilik klaim harus nasabah terdaftar")
        existing = db.get(Party, owner.party_id) if owner is not None and owner.party_id else None
        # filed on behalf of a registered policyholder: keep one party (NIK / phone / bank) for history and link analysis
        party = upsert_party(db, claimant_data, existing) if (claimant_data or existing is None) else existing
    data.pop("channel", None)
    if not party.name:
        raise Invalid("CLAIMANT_NAME_REQUIRED", "Claimant name is required", "Nama pelapor wajib diisi")

    claim = Claim(
        claim_number=next_claim_number(db),
        claim_type=claim_type,
        status=ClaimStatus.DRAFT,
        channel=channel,
        data_class=data_class,
        owner_user_id=owner_id,
        created_by_user_id=principal.user_id if principal.user_id != "integration" else None,
        claimant_party_id=party.id,
        **{k: v for k, v in data.items() if k in CLAIM_FIELDS},
    )
    db.add(claim)
    db.flush()
    audit(db, principal, "CLAIM_CREATED", claim_id=claim.id, entity_type="claim", entity_id=claim.id,
          details={"claim_number": claim.claim_number, "channel": channel, "type": claim_type})
    return claim


def get_claim(db: Session, claim_id: str) -> Claim:
    claim = db.get(Claim, claim_id)
    if claim is None or claim.is_historical:
        raise NotFound("CLAIM_NOT_FOUND", "Claim not found", "Klaim tidak ditemukan")
    return claim


def ensure_access(principal: Principal, claim: Claim, write: bool = False) -> None:
    if principal.is_staff:
        if write and principal.has(Role.SURVEYOR) and not principal.has(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN, Role.COMMITTEE, Role.SIU):
            return  # surveyors may add findings to assigned claims; checked in the survey service
        return
    if principal.has(Role.INTEGRATION):
        if claim.channel in (Channel.API, Channel.WHATSAPP):
            return
        raise Forbidden("FORBIDDEN", "Integration clients can only access claims they created")
    if principal.has(Role.POLICYHOLDER) and claim.owner_user_id == principal.user_id:
        return
    raise NotFound("CLAIM_NOT_FOUND", "Claim not found", "Klaim tidak ditemukan")  # do not reveal existence


def update_claim(db: Session, principal: Principal, claim: Claim, patch: dict[str, Any]) -> Claim:
    ensure_access(principal, claim, write=True)
    if claim.status in FINAL_CLAIM_STATUSES:
        raise Conflict("CLAIM_CLOSED", "The claim is closed", "Klaim sudah ditutup")
    if claim.status not in EDITABLE_STATUSES and not principal.is_staff:
        raise Conflict("CLAIM_LOCKED", "The claim is being reviewed and can no longer be edited", "Klaim sedang ditinjau dan tidak dapat diubah")
    data = {k: v for k, v in patch.items() if k in CLAIM_FIELDS or k == "claimant"}
    claimant = data.pop("claimant", None)
    _validate_claim_fields(data)
    changed = {}
    for key, value in data.items():
        if getattr(claim, key) != value:
            changed[key] = True
            setattr(claim, key, value)
    if claimant:
        party = db.get(Party, claim.claimant_party_id) if claim.claimant_party_id else None
        claim.claimant_party_id = upsert_party(db, claimant, party).id
        changed["claimant"] = True
    if changed:
        audit(db, principal, "CLAIM_UPDATED", claim_id=claim.id, entity_type="claim", entity_id=claim.id, details={"fields": sorted(changed)})
    return claim


def active_file_count(db: Session, claim_id: str) -> int:
    return db.scalar(select(func.count(UploadedFile.id)).where(UploadedFile.claim_id == claim_id,
                                                               UploadedFile.status.in_([s.value for s in ACTIVE_FILE_STATUSES]))) or 0


def submit_claim(db: Session, principal: Principal, claim: Claim) -> Claim:
    ensure_access(principal, claim, write=True)
    if claim.status != ClaimStatus.DRAFT:
        raise Conflict("ALREADY_SUBMITTED", "The claim was already submitted", "Klaim sudah diajukan")
    missing = [f for f in ("policy_number", "incident_date", "peril") if not getattr(claim, f)]
    if missing:
        raise Invalid("MISSING_CLAIM_DETAILS", f"Please complete: {', '.join(missing)}", f"Mohon lengkapi: {', '.join(missing)}", fields=missing)
    if active_file_count(db, claim.id) == 0:
        raise Invalid("NO_DOCUMENTS", "Upload at least one document before submitting", "Unggah minimal satu dokumen sebelum mengajukan")
    claim.submitted_at = utcnow()
    set_status(db, claim, ClaimStatus.SUBMITTED, principal, "submitted")
    audit(db, principal, "CLAIM_SUBMITTED", claim_id=claim.id, entity_type="claim", entity_id=claim.id)
    return claim


def withdraw_claim(db: Session, principal: Principal, claim: Claim, reason: str | None) -> Claim:
    ensure_access(principal, claim, write=True)
    if claim.status in FINAL_CLAIM_STATUSES or claim.status == ClaimStatus.PENDING_APPROVAL:
        raise Conflict("CANNOT_WITHDRAW", "This claim can no longer be withdrawn", "Klaim ini tidak dapat dibatalkan lagi")
    set_status(db, claim, ClaimStatus.WITHDRAWN, principal, reason or "withdrawn")
    claim.closed_at = utcnow()
    audit(db, principal, "CLAIM_WITHDRAWN", claim_id=claim.id, entity_type="claim", entity_id=claim.id, details={"reason": reason})
    return claim
