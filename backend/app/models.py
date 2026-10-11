"""ORM model. Key entities follow the PRD: Claim, Policy, Party, Vehicle, Document, Page, ExtractedField,
DamageFinding, Check, Flag, Recommendation, Decision, AuditEvent — plus operational tables (versioned rule /
checklist configuration, price list, jobs, webhooks, SIU cases, message drafts, surveys)."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config import get_settings
from app.db import Base, EncryptedJSON, EncryptedString, JSONType, UTCDateTime, Vector, new_id, utcnow

EMBEDDING_DIM = get_settings().embedding_dim


def _id() -> Mapped[str]:
    return mapped_column(String(36), primary_key=True, default=new_id)


def _created() -> Mapped[datetime]:
    return mapped_column(UTCDateTime, default=utcnow, nullable=False)


# --------------------------------------------------------------------------------------------- people & access
class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = _id()
    username: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    email: Mapped[str | None] = mapped_column(String(200))
    full_name: Mapped[str] = mapped_column(String(200))
    roles: Mapped[list[str]] = mapped_column(JSONType, default=list)
    authority_limit: Mapped[int | None] = mapped_column(BigInteger)  # IDR; None = role default
    branch: Mapped[str | None] = mapped_column(String(80))
    region: Mapped[str | None] = mapped_column(String(80))
    locale: Mapped[str] = mapped_column(String(5), default="id")
    password_hash: Mapped[str | None] = mapped_column(String(255))
    external_subject: Mapped[str | None] = mapped_column(String(255), unique=True)  # Keycloak "sub"
    party_id: Mapped[str | None] = mapped_column(ForeignKey("parties.id"))
    max_open_claims: Mapped[int] = mapped_column(Integer, default=40)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Party(Base):
    """A person or company: claimant, insured, driver, third party."""

    __tablename__ = "parties"

    id: Mapped[str] = _id()
    kind: Mapped[str] = mapped_column(String(10), default="PERSON")  # PERSON | COMPANY
    name: Mapped[str] = mapped_column(String(200))
    nik: Mapped[str | None] = mapped_column(EncryptedString)
    nik_hash: Mapped[str | None] = mapped_column(String(40), index=True)
    birth_date: Mapped[date | None] = mapped_column(Date)
    phone: Mapped[str | None] = mapped_column(EncryptedString)
    phone_hash: Mapped[str | None] = mapped_column(String(40), index=True)
    email: Mapped[str | None] = mapped_column(EncryptedString)
    address: Mapped[str | None] = mapped_column(EncryptedString)
    address_key: Mapped[str | None] = mapped_column(String(40), index=True)  # blind index of normalised address
    bank_name: Mapped[str | None] = mapped_column(String(80))
    bank_account: Mapped[str | None] = mapped_column(EncryptedString)
    bank_account_hash: Mapped[str | None] = mapped_column(String(40), index=True)
    bank_account_holder: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = _created()


# ------------------------------------------------------------------------------------------ policy (core system)
class Policy(Base):
    """Local copy of the policy from the core policy system (or the mock core system in development)."""

    __tablename__ = "policies"

    id: Mapped[str] = _id()
    policy_number: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    product: Mapped[str] = mapped_column(String(30), default="MOTOR")
    insured_name: Mapped[str] = mapped_column(String(200))
    insured_kind: Mapped[str] = mapped_column(String(10), default="PERSON")
    insured_nik_hash: Mapped[str | None] = mapped_column(String(40), index=True)
    insured_phone_hash: Mapped[str | None] = mapped_column(String(40))
    coverage_type: Mapped[str] = mapped_column(String(20))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    original_inception_date: Mapped[date | None] = mapped_column(Date)  # first-ever inception (renewals)
    sum_insured: Mapped[int] = mapped_column(BigInteger)
    deductible_amount: Mapped[int | None] = mapped_column(BigInteger)  # own risk per event (partial loss)
    deductible_rules: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    extensions: Mapped[list[str]] = mapped_column(JSONType, default=list)
    tpl_limit: Mapped[int | None] = mapped_column(BigInteger)
    notification_deadline_days: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE")
    endorsements: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    branch: Mapped[str | None] = mapped_column(String(80))
    source: Mapped[str] = mapped_column(String(10), default="LOCAL")  # LOCAL (mock core) | CORE (cache)
    fetched_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    vehicles: Mapped[list[Vehicle]] = relationship(back_populates="policy", cascade="all, delete-orphan")


class Vehicle(Base):
    __tablename__ = "vehicles"

    id: Mapped[str] = _id()
    policy_id: Mapped[str | None] = mapped_column(ForeignKey("policies.id"), index=True)
    plate: Mapped[str | None] = mapped_column(String(20), index=True)
    chassis_number: Mapped[str | None] = mapped_column(String(30), index=True)
    engine_number: Mapped[str | None] = mapped_column(String(30))
    make: Mapped[str | None] = mapped_column(String(60))
    model: Mapped[str | None] = mapped_column(String(80))
    year: Mapped[int | None] = mapped_column(Integer)
    color: Mapped[str | None] = mapped_column(String(40))
    category: Mapped[str] = mapped_column(String(20), default="CAR")
    cc: Mapped[int | None] = mapped_column(Integer)
    market_value: Mapped[int | None] = mapped_column(BigInteger)
    usage: Mapped[str] = mapped_column(String(20), default="PRIVATE")

    policy: Mapped[Policy | None] = relationship(back_populates="vehicles")


# ------------------------------------------------------------------------------------------------------- claims
class Claim(Base):
    __tablename__ = "claims"
    __table_args__ = (Index("ix_claims_queue", "status", "priority_score"),)

    id: Mapped[str] = _id()
    claim_number: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    claim_type: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30), default="DRAFT", index=True)
    channel: Mapped[str] = mapped_column(String(20), default="PORTAL")
    data_class: Mapped[str] = mapped_column(String(20), default="REAL")

    policy_number: Mapped[str | None] = mapped_column(String(60), index=True)
    policy_id: Mapped[str | None] = mapped_column(ForeignKey("policies.id"))
    vehicle_id: Mapped[str | None] = mapped_column(ForeignKey("vehicles.id"))
    owner_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    claimant_party_id: Mapped[str | None] = mapped_column(ForeignKey("parties.id"))

    incident_date: Mapped[date | None] = mapped_column(Date)
    incident_time: Mapped[str | None] = mapped_column(String(5))
    incident_location: Mapped[str | None] = mapped_column(Text)
    incident_lat: Mapped[float | None] = mapped_column(Float)
    incident_lon: Mapped[float | None] = mapped_column(Float)
    incident_region: Mapped[str | None] = mapped_column(String(80))
    peril: Mapped[str | None] = mapped_column(String(30))
    narrative: Mapped[str | None] = mapped_column(Text)
    third_party_involved: Mapped[bool] = mapped_column(Boolean, default=False)
    driver_name: Mapped[str | None] = mapped_column(String(200))
    workshop_name: Mapped[str | None] = mapped_column(String(200))

    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, index=True)
    triaged_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    first_opened_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    pipeline_status: Mapped[str] = mapped_column(String(20), default="IDLE")
    pipeline_error: Mapped[str | None] = mapped_column(Text)
    last_run_id: Mapped[str | None] = mapped_column(String(36))
    checklist_status: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)

    assigned_to_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    assigned_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    approval_role_required: Mapped[str | None] = mapped_column(String(20))
    queue: Mapped[str | None] = mapped_column(String(30))
    priority_score: Mapped[float] = mapped_column(Float, default=0.0)
    sla_due_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    sla_paused_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    sla_breached: Mapped[bool] = mapped_column(Boolean, default=False)

    recommendation_status: Mapped[str | None] = mapped_column(String(30))
    recommendation_confidence: Mapped[float | None] = mapped_column(Float)
    fraud_score: Mapped[float | None] = mapped_column(Float)
    anomaly_score: Mapped[float | None] = mapped_column(Float)
    loss_kind: Mapped[str | None] = mapped_column(String(10))
    damage_low: Mapped[int | None] = mapped_column(BigInteger)
    damage_high: Mapped[int | None] = mapped_column(BigInteger)
    net_payable_low: Mapped[int | None] = mapped_column(BigInteger)
    net_payable_high: Mapped[int | None] = mapped_column(BigInteger)
    approved_amount: Mapped[int | None] = mapped_column(BigInteger)

    audit_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    is_historical: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    historical_outcome: Mapped[str | None] = mapped_column(String(30))
    historical_amount: Mapped[int | None] = mapped_column(BigInteger)
    historical_meta: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)

    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    policy: Mapped[Policy | None] = relationship()
    vehicle: Mapped[Vehicle | None] = relationship()
    claimant: Mapped[Party | None] = relationship(foreign_keys=[claimant_party_id])
    assigned_to: Mapped[User | None] = relationship(foreign_keys=[assigned_to_user_id])
    owner: Mapped[User | None] = relationship(foreign_keys=[owner_user_id])


class UploadedFile(Base):
    __tablename__ = "files"

    id: Mapped[str] = _id()
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    original_filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(10))  # pdf | jpeg | png | heic
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    storage_key: Mapped[str] = mapped_column(String(255))
    page_count: Mapped[int] = mapped_column(Integer, default=1)
    declared_type: Mapped[str | None] = mapped_column(String(30))
    declared_slot: Mapped[str | None] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="RECEIVED")
    quality: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    needs_retake: Mapped[bool] = mapped_column(Boolean, default=False)
    retake_dismissed: Mapped[bool] = mapped_column(Boolean, default=False)
    exif: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    duplicate_of_file_id: Mapped[str | None] = mapped_column(String(36))
    superseded_by_file_id: Mapped[str | None] = mapped_column(String(36))
    processing_error: Mapped[str | None] = mapped_column(Text)
    uploaded_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = _created()
    processed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Document(Base):
    """A logical document (one or more pages) after page classification and PDF splitting."""

    __tablename__ = "documents"

    id: Mapped[str] = _id()
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    file_id: Mapped[str] = mapped_column(ForeignKey("files.id"))
    doc_type: Mapped[str] = mapped_column(String(30), index=True)
    classification_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE")  # ACTIVE | DUPLICATE | INACTIVE
    duplicate_of_document_id: Mapped[str | None] = mapped_column(String(36))
    extraction_status: Mapped[str] = mapped_column(String(20), default="PENDING")  # PENDING|DONE|NEEDS_HUMAN|SKIPPED
    extraction_notes: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    signature: Mapped[str] = mapped_column(String(64), default="")  # hash of page ids + class (re-split detection)
    created_at: Mapped[datetime] = _created()

    pages: Mapped[list[Page]] = relationship(back_populates="document", order_by="Page.page_index")


class Page(Base):
    __tablename__ = "pages"

    id: Mapped[str] = _id()
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    file_id: Mapped[str] = mapped_column(ForeignKey("files.id"), index=True)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id"), index=True)
    page_index: Mapped[int] = mapped_column(Integer, default=0)
    image_key: Mapped[str | None] = mapped_column(String(255))
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    has_text_layer: Mapped[bool] = mapped_column(Boolean, default=False)
    is_photo: Mapped[bool] = mapped_column(Boolean, default=False)

    page_class: Mapped[str | None] = mapped_column(String(30))
    class_confidence: Mapped[float | None] = mapped_column(Float)
    class_scores: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    class_source: Mapped[str | None] = mapped_column(String(20))  # model | keywords | declared | officer

    ocr_engine: Mapped[str | None] = mapped_column(String(40))
    ocr_text: Mapped[str | None] = mapped_column(EncryptedString)
    ocr_lines: Mapped[list[dict[str, Any]] | None] = mapped_column(EncryptedJSON)
    ocr_confidence: Mapped[float | None] = mapped_column(Float)
    readable: Mapped[bool | None] = mapped_column(Boolean)

    quality: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    needs_retake: Mapped[bool] = mapped_column(Boolean, default=False)

    phash: Mapped[str | None] = mapped_column(String(16), index=True)
    dhash: Mapped[str | None] = mapped_column(String(16))
    low_entropy: Mapped[bool] = mapped_column(Boolean, default=False)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    embedding_model: Mapped[str | None] = mapped_column(String(80))

    viewpoint: Mapped[str | None] = mapped_column(String(20))
    viewpoint_confidence: Mapped[float | None] = mapped_column(Float)
    viewpoint_source: Mapped[str | None] = mapped_column(String(20))
    vehicle_detected: Mapped[bool | None] = mapped_column(Boolean)
    vehicle_bbox: Mapped[list[float] | None] = mapped_column(JSONType)
    dominant_color: Mapped[str | None] = mapped_column(String(20))
    plate_text: Mapped[str | None] = mapped_column(String(20))
    plate_confidence: Mapped[float | None] = mapped_column(Float)
    chassis_text: Mapped[str | None] = mapped_column(String(30))

    exif: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    duplicate_of_page_id: Mapped[str | None] = mapped_column(String(36))
    duplicate_kind: Mapped[str | None] = mapped_column(String(20))
    steps_done: Mapped[list[str]] = mapped_column(JSONType, default=list)
    created_at: Mapped[datetime] = _created()

    document: Mapped[Document | None] = relationship(back_populates="pages")


class ExtractedField(Base):
    __tablename__ = "extracted_fields"
    __table_args__ = (Index("ix_fields_claim_doc", "claim_id", "document_id"),)

    id: Mapped[str] = _id()
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"))
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"))
    doc_type: Mapped[str] = mapped_column(String(30))
    page_id: Mapped[str | None] = mapped_column(String(36))
    field_name: Mapped[str] = mapped_column(String(60))
    value: Mapped[Any] = mapped_column(EncryptedJSON, nullable=True)
    raw_text: Mapped[str | None] = mapped_column(EncryptedString)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    bbox: Mapped[list[float] | None] = mapped_column(JSONType)
    status: Mapped[str] = mapped_column(String(20), default="EXTRACTED")
    source: Mapped[str] = mapped_column(String(20), default="RULES")
    is_key_field: Mapped[bool] = mapped_column(Boolean, default=False)
    validation: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    extractor_version: Mapped[str | None] = mapped_column(String(40))
    reviewed_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class FieldCorrection(Base):
    """Officer corrections — become training data (CL-FR-23)."""

    __tablename__ = "field_corrections"

    id: Mapped[str] = _id()
    field_id: Mapped[str] = mapped_column(ForeignKey("extracted_fields.id"), index=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    document_id: Mapped[str] = mapped_column(String(36))
    page_id: Mapped[str | None] = mapped_column(String(36))
    doc_type: Mapped[str] = mapped_column(String(30))
    field_name: Mapped[str] = mapped_column(String(60))
    old_value: Mapped[Any] = mapped_column(EncryptedJSON, nullable=True)
    new_value: Mapped[Any] = mapped_column(EncryptedJSON, nullable=True)
    old_confidence: Mapped[float | None] = mapped_column(Float)
    old_source: Mapped[str | None] = mapped_column(String(20))
    bbox: Mapped[list[float] | None] = mapped_column(JSONType)
    corrected_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created()
    exported_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class DamageFinding(Base):
    __tablename__ = "damage_findings"

    id: Mapped[str] = _id()
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    page_id: Mapped[str | None] = mapped_column(ForeignKey("pages.id"))
    part: Mapped[str] = mapped_column(String(40))
    damage_type: Mapped[str] = mapped_column(String(30))
    severity: Mapped[str] = mapped_column(String(20))
    repair_action: Mapped[str] = mapped_column(String(20))
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    bbox: Mapped[list[float] | None] = mapped_column(JSONType)
    polygon: Mapped[list[list[float]] | None] = mapped_column(JSONType)
    area_ratio: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(20), default="MODEL")
    model_version: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE")  # ACTIVE | REJECTED
    note: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created()


class Check(Base):
    __tablename__ = "checks"
    __table_args__ = (Index("ix_checks_claim_current", "claim_id", "is_current"),)

    id: Mapped[str] = _id()
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"))
    run_id: Mapped[str | None] = mapped_column(String(36))
    category: Mapped[str] = mapped_column(String(20))
    code: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20))
    severity: Mapped[str] = mapped_column(String(10), default="LOW")
    hard: Mapped[bool] = mapped_column(Boolean, default=False)  # a hard coverage failure (drives "likely not covered")
    params: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    rule_key: Mapped[str | None] = mapped_column(String(60))
    rule_version: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(20), default="PIPELINE")
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()


class Flag(Base):
    """Fraud / anomaly signal with reason code. A flag can route to investigation but never declines (CL-FR-64)."""

    __tablename__ = "flags"
    __table_args__ = (Index("ix_flags_claim_current", "claim_id", "is_current"),)

    id: Mapped[str] = _id()
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"))
    run_id: Mapped[str | None] = mapped_column(String(36))
    category: Mapped[str] = mapped_column(String(20))
    code: Mapped[str] = mapped_column(String(60))
    severity: Mapped[str] = mapped_column(String(10))
    weight: Mapped[float] = mapped_column(Float, default=0.0)
    critical: Mapped[bool] = mapped_column(Boolean, default=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    signature: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(20), default="OPEN")
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    reviewed_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    review_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


class Recommendation(Base):
    __tablename__ = "recommendations"

    id: Mapped[str] = _id()
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    run_id: Mapped[str | None] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(30))
    raw_confidence: Mapped[float] = mapped_column(Float)
    confidence: Mapped[float] = mapped_column(Float)
    damage_low: Mapped[int | None] = mapped_column(BigInteger)
    damage_high: Mapped[int | None] = mapped_column(BigInteger)
    gross_low: Mapped[int | None] = mapped_column(BigInteger)
    gross_high: Mapped[int | None] = mapped_column(BigInteger)
    net_payable_low: Mapped[int | None] = mapped_column(BigInteger)
    net_payable_high: Mapped[int | None] = mapped_column(BigInteger)
    deductible: Mapped[int | None] = mapped_column(BigInteger)
    fraud_score: Mapped[float | None] = mapped_column(Float)
    reasons: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    next_step: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    narrative: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    narrative_source: Mapped[str] = mapped_column(String(20), default="TEMPLATE")
    payable_breakdown: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    routing: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    facts: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)  # reproducibility snapshot
    model_versions: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    rule_versions: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()


class Decision(Base):
    __tablename__ = "decisions"

    id: Mapped[str] = _id()
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    recommendation_id: Mapped[str | None] = mapped_column(ForeignKey("recommendations.id"))
    decision_type: Mapped[str] = mapped_column(String(30))
    reason_code: Mapped[str] = mapped_column(String(60))
    notes: Mapped[str | None] = mapped_column(Text)
    amount_approved: Mapped[int | None] = mapped_column(BigInteger)
    decided_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    decided_role: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    required_approval_role: Mapped[str | None] = mapped_column(String(20))
    approved_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    approval_note: Mapped[str | None] = mapped_column(Text)
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    recommendation_status: Mapped[str | None] = mapped_column(String(30))
    recommendation_confidence: Mapped[float | None] = mapped_column(Float)
    recommendation_raw_confidence: Mapped[float | None] = mapped_column(Float)
    agrees_with_recommendation: Mapped[bool | None] = mapped_column(Boolean)
    requested_items: Mapped[list[str]] = mapped_column(JSONType, default=list)
    created_at: Mapped[datetime] = _created()


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_claim_action", "claim_id", "action"),)

    id: Mapped[str] = _id()
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    actor_user_id: Mapped[str | None] = mapped_column(String(36), index=True)
    actor_username: Mapped[str | None] = mapped_column(String(120))
    actor_roles: Mapped[list[str]] = mapped_column(JSONType, default=list)
    action: Mapped[str] = mapped_column(String(60), index=True)
    claim_id: Mapped[str | None] = mapped_column(String(36))
    entity_type: Mapped[str | None] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(36))
    details: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    ip: Mapped[str | None] = mapped_column(String(64))


# ------------------------------------------------------------------------------------------ configuration
class ConfigVersion(Base):
    """Versioned, admin-editable configuration: GoRules decision tables, document checklists, settings."""

    __tablename__ = "config_versions"
    __table_args__ = (UniqueConstraint("kind", "key", "version", name="uq_config_version"),)

    id: Mapped[str] = _id()
    kind: Mapped[str] = mapped_column(String(20))
    key: Mapped[str] = mapped_column(String(60), index=True)
    version: Mapped[int] = mapped_column(Integer)
    content: Mapped[dict[str, Any]] = mapped_column(JSONType)
    status: Mapped[str] = mapped_column(String(20), default="DRAFT")
    notes: Mapped[str | None] = mapped_column(Text)
    test_report: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    created_by_user_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = _created()
    published_by_user_id: Mapped[str | None] = mapped_column(String(36))
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class PriceListItem(Base):
    __tablename__ = "price_list"
    __table_args__ = (Index("ix_price_lookup", "make", "model", "part"),)

    id: Mapped[str] = _id()
    make: Mapped[str] = mapped_column(String(60))  # "*" = generic fallback
    model: Mapped[str] = mapped_column(String(80))  # "*" = all models of the make
    year_from: Mapped[int] = mapped_column(Integer, default=1990)
    year_to: Mapped[int] = mapped_column(Integer, default=2100)
    part: Mapped[str] = mapped_column(String(40))
    price_low: Mapped[int] = mapped_column(BigInteger)
    price_high: Mapped[int] = mapped_column(BigInteger)
    source: Mapped[str] = mapped_column(String(40), default="INSURER")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class LaborRate(Base):
    __tablename__ = "labor_rates"

    id: Mapped[str] = _id()
    region: Mapped[str] = mapped_column(String(80), unique=True)  # "DEFAULT" fallback
    rate_per_hour: Mapped[int] = mapped_column(BigInteger)
    paint_per_panel: Mapped[int] = mapped_column(BigInteger)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class LaborNorm(Base):
    __tablename__ = "labor_norms"
    __table_args__ = (UniqueConstraint("part_group", "action", name="uq_labor_norm"),)

    id: Mapped[str] = _id()
    part_group: Mapped[str] = mapped_column(String(30))  # PANEL | BUMPER | GLASS | LAMP | MIRROR | WHEEL | *
    action: Mapped[str] = mapped_column(String(20))
    hours_low: Mapped[float] = mapped_column(Float)
    hours_high: Mapped[float] = mapped_column(Float)


class PriceListGap(Base):
    __tablename__ = "price_list_gaps"
    __table_args__ = (UniqueConstraint("make", "model", "year", "part", name="uq_price_gap"),)

    id: Mapped[str] = _id()
    make: Mapped[str] = mapped_column(String(60))
    model: Mapped[str] = mapped_column(String(80))
    year: Mapped[int | None] = mapped_column(Integer)
    part: Mapped[str] = mapped_column(String(40))
    occurrences: Mapped[int] = mapped_column(Integer, default=1)
    last_claim_id: Mapped[str | None] = mapped_column(String(36))
    first_seen_at: Mapped[datetime] = _created()
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)


class Counter(Base):
    __tablename__ = "counters"

    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[int] = mapped_column(BigInteger, default=0)


# ------------------------------------------------------------------------------------------ operations
class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_pick", "status", "run_after", "priority"),)

    id: Mapped[str] = _id()
    kind: Mapped[str] = mapped_column(String(20))
    claim_id: Mapped[str | None] = mapped_column(String(36), index=True)
    status: Mapped[str] = mapped_column(String(20), default="QUEUED")
    priority: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5)
    run_after: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    locked_by: Mapped[str | None] = mapped_column(String(80))
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class PipelineRun(Base):
    __tablename__ = "pipeline_runs"

    id: Mapped[str] = _id()
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    trigger: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="RUNNING")
    started_at: Mapped[datetime] = _created()
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    state: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)  # hand-over between steps (separate transactions)
    model_versions: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    rule_versions: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    error: Mapped[str | None] = mapped_column(Text)


class WebhookSubscription(Base):
    __tablename__ = "webhook_subscriptions"

    id: Mapped[str] = _id()
    name: Mapped[str] = mapped_column(String(120))
    url: Mapped[str] = mapped_column(String(500))
    secret: Mapped[str] = mapped_column(EncryptedString)
    events: Mapped[list[str]] = mapped_column(JSONType, default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()


class WebhookDelivery(Base):
    __tablename__ = "webhook_deliveries"

    id: Mapped[str] = _id()
    subscription_id: Mapped[str] = mapped_column(ForeignKey("webhook_subscriptions.id"), index=True)
    event: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONType)
    status: Mapped[str] = mapped_column(String(20), default="PENDING")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_status_code: Mapped[int | None] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    delivered_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class SIUCase(Base):
    __tablename__ = "siu_cases"

    id: Mapped[str] = _id()
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    status: Mapped[str] = mapped_column(String(30), default="OPEN")
    referred_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    assigned_to_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    reason_codes: Mapped[list[str]] = mapped_column(JSONType, default=list)
    notes: Mapped[str | None] = mapped_column(Text)
    outcome_note: Mapped[str | None] = mapped_column(Text)
    leakage_amount: Mapped[int | None] = mapped_column(BigInteger)
    opened_at: Mapped[datetime] = _created()
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class MessageDraft(Base):
    """Customer message drafts — always reviewed by a human before sending (CL-FR-74)."""

    __tablename__ = "message_drafts"

    id: Mapped[str] = _id()
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    channel: Mapped[str] = mapped_column(String(20), default="PORTAL")
    subject: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    body: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    source: Mapped[str] = mapped_column(String(20), default="TEMPLATE")
    status: Mapped[str] = mapped_column(String(20), default="DRAFT")
    created_by_user_id: Mapped[str | None] = mapped_column(String(36))
    sent_by_user_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = _created()
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class SurveyAssignment(Base):
    """Surveyor inspection when damage confidence is low or value is high (CL-FR-83, P1)."""

    __tablename__ = "survey_assignments"

    id: Mapped[str] = _id()
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    surveyor_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    reason: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20), default="ASSIGNED")
    due_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    report: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    assigned_by_user_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = _created()
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
