"""Domain enumerations shared by the API, pipeline, rules and UI."""
from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    POLICYHOLDER = "policyholder"
    OFFICER = "officer"
    SUPERVISOR = "supervisor"
    COMMITTEE = "committee"
    SIU = "siu"
    SURVEYOR = "surveyor"
    ADMIN = "admin"
    INTEGRATION = "integration"


STAFF_ROLES = {Role.OFFICER, Role.SUPERVISOR, Role.COMMITTEE, Role.SIU, Role.SURVEYOR, Role.ADMIN}
DECIDER_ROLES = {Role.OFFICER, Role.SUPERVISOR, Role.COMMITTEE}
# Approval hierarchy used for authority limits and sign-off.
APPROVAL_RANK = {Role.OFFICER: 1, Role.SUPERVISOR: 2, Role.COMMITTEE: 3}


class ClaimType(StrEnum):
    MOTOR_OD = "MOTOR_OD"  # own damage (partial loss)
    MOTOR_TL = "MOTOR_TL"  # total loss
    MOTOR_TPL = "MOTOR_TPL"  # third-party liability
    HEALTH = "HEALTH"  # P1 (feature-flagged)


class ClaimStatus(StrEnum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    PROCESSING = "PROCESSING"
    AWAITING_DOCUMENTS = "AWAITING_DOCUMENTS"
    TRIAGED = "TRIAGED"
    IN_REVIEW = "IN_REVIEW"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    INFO_REQUESTED = "INFO_REQUESTED"
    REFERRED_TO_SIU = "REFERRED_TO_SIU"
    APPROVED = "APPROVED"
    DECLINED = "DECLINED"
    WITHDRAWN = "WITHDRAWN"
    CLOSED = "CLOSED"


FINAL_CLAIM_STATUSES = {ClaimStatus.APPROVED, ClaimStatus.DECLINED, ClaimStatus.WITHDRAWN, ClaimStatus.CLOSED}
# Statuses in which the customer (or an officer on their behalf) may add documents.
UPLOADABLE_STATUSES = {
    ClaimStatus.DRAFT,
    ClaimStatus.SUBMITTED,
    ClaimStatus.PROCESSING,
    ClaimStatus.AWAITING_DOCUMENTS,
    ClaimStatus.INFO_REQUESTED,
    ClaimStatus.TRIAGED,
    ClaimStatus.IN_REVIEW,
    ClaimStatus.REFERRED_TO_SIU,
}
# Statuses in which the SLA clock is paused (waiting for the customer).
SLA_PAUSED_STATUSES = {ClaimStatus.AWAITING_DOCUMENTS, ClaimStatus.INFO_REQUESTED, ClaimStatus.DRAFT}


class Channel(StrEnum):
    PORTAL = "PORTAL"
    OFFICER = "OFFICER"
    WHATSAPP = "WHATSAPP"
    API = "API"
    BULK_IMPORT = "BULK_IMPORT"


class DataClass(StrEnum):
    """Data classification used by the LLM privacy gate."""

    REAL = "REAL"
    SYNTHETIC = "SYNTHETIC"
    DEIDENTIFIED = "DEIDENTIFIED"


class Peril(StrEnum):
    COLLISION = "COLLISION"
    FLOOD = "FLOOD"
    RIOT = "RIOT"
    EARTHQUAKE = "EARTHQUAKE"
    TERRORISM = "TERRORISM"
    THEFT = "THEFT"
    FIRE = "FIRE"
    FALLING_OBJECT = "FALLING_OBJECT"
    OTHER = "OTHER"


class CoverageType(StrEnum):
    COMPREHENSIVE = "COMPREHENSIVE"  # "All Risk" / Gabungan
    TLO = "TLO"  # Total Loss Only


class Extension(StrEnum):
    FLOOD = "FLOOD"  # banjir, angin topan, badai, hujan es, tanah longsor
    RSMDCC = "RSMDCC"  # riot, strike, malicious damage, civil commotion (huru-hara)
    EQVET = "EQVET"  # earthquake, volcanic eruption, tsunami
    TS = "TS"  # terrorism & sabotage
    TPL = "TPL"  # third-party liability
    PA_DRIVER = "PA_DRIVER"
    PA_PASSENGER = "PA_PASSENGER"
    AUTHORIZED_WORKSHOP = "AUTHORIZED_WORKSHOP"


class LossKind(StrEnum):
    PARTIAL = "PARTIAL"
    TOTAL = "TOTAL"


class VehicleCategory(StrEnum):
    CAR = "CAR"
    PICKUP = "PICKUP"
    TRUCK = "TRUCK"
    BUS = "BUS"
    MOTORCYCLE = "MOTORCYCLE"


class DocType(StrEnum):
    KTP = "KTP"
    SIM = "SIM"
    STNK = "STNK"
    POLICY_SCHEDULE = "POLICY_SCHEDULE"
    CLAIM_FORM = "CLAIM_FORM"
    POLICE_REPORT = "POLICE_REPORT"
    REPAIR_ESTIMATE = "REPAIR_ESTIMATE"
    INVOICE = "INVOICE"
    KWITANSI = "KWITANSI"
    BANK_BOOK = "BANK_BOOK"
    DAMAGE_PHOTO = "DAMAGE_PHOTO"
    SCENE_PHOTO = "SCENE_PHOTO"
    OTHER = "OTHER"
    # P1 health claims
    MEDICAL_RESUME = "MEDICAL_RESUME"
    HOSPITAL_INVOICE = "HOSPITAL_INVOICE"
    LAB_RESULT = "LAB_RESULT"


PHOTO_DOC_TYPES = {DocType.DAMAGE_PHOTO, DocType.SCENE_PHOTO}
# Documents whose extracted content is personal data (privacy gate, log masking, extra encryption scope).
PII_DOC_TYPES = {
    DocType.KTP,
    DocType.SIM,
    DocType.STNK,
    DocType.BANK_BOOK,
    DocType.CLAIM_FORM,
    DocType.POLICE_REPORT,
    DocType.POLICY_SCHEDULE,
    DocType.KWITANSI,
    DocType.MEDICAL_RESUME,
    DocType.HOSPITAL_INVOICE,
    DocType.LAB_RESULT,
}
# Single-page identity documents (front/back of the same card may be merged).
CARD_DOC_TYPES = {DocType.KTP, DocType.SIM, DocType.STNK, DocType.BANK_BOOK, DocType.KWITANSI}
MULTI_PAGE_DOC_TYPES = {
    DocType.POLICY_SCHEDULE,
    DocType.CLAIM_FORM,
    DocType.POLICE_REPORT,
    DocType.REPAIR_ESTIMATE,
    DocType.INVOICE,
    DocType.MEDICAL_RESUME,
    DocType.HOSPITAL_INVOICE,
    DocType.LAB_RESULT,
}


class PhotoSlot(StrEnum):
    FRONT_LEFT = "FRONT_LEFT"
    FRONT_RIGHT = "FRONT_RIGHT"
    REAR_LEFT = "REAR_LEFT"
    REAR_RIGHT = "REAR_RIGHT"
    DAMAGE_CLOSEUP = "DAMAGE_CLOSEUP"
    PLATE = "PLATE"
    ODOMETER = "ODOMETER"
    CHASSIS = "CHASSIS"
    SCENE = "SCENE"


class Viewpoint(StrEnum):
    FRONT = "FRONT"
    REAR = "REAR"
    LEFT = "LEFT"
    RIGHT = "RIGHT"
    FRONT_LEFT = "FRONT_LEFT"
    FRONT_RIGHT = "FRONT_RIGHT"
    REAR_LEFT = "REAR_LEFT"
    REAR_RIGHT = "REAR_RIGHT"
    CLOSE_UP = "CLOSE_UP"
    INTERIOR = "INTERIOR"
    UNKNOWN = "UNKNOWN"


class FileStatus(StrEnum):
    RECEIVED = "RECEIVED"
    PROCESSED = "PROCESSED"
    FAILED = "FAILED"
    DUPLICATE = "DUPLICATE"
    SUPERSEDED = "SUPERSEDED"
    DELETED = "DELETED"


ACTIVE_FILE_STATUSES = {FileStatus.RECEIVED, FileStatus.PROCESSED, FileStatus.FAILED}


class CheckStatus(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    WARN = "WARN"
    INFO = "INFO"
    NOT_EVALUATED = "NOT_EVALUATED"


class Severity(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


SEVERITY_RANK = {Severity.LOW: 1, Severity.MEDIUM: 2, Severity.HIGH: 3, Severity.CRITICAL: 4}


class CheckCategory(StrEnum):
    COMPLETENESS = "COMPLETENESS"
    QUALITY = "QUALITY"
    CLASSIFICATION = "CLASSIFICATION"
    DUPLICATE = "DUPLICATE"
    EXTRACTION = "EXTRACTION"
    ARITHMETIC = "ARITHMETIC"
    CONSISTENCY = "CONSISTENCY"
    COVERAGE = "COVERAGE"
    DAMAGE = "DAMAGE"
    INTEGRITY = "INTEGRITY"
    SEMANTIC = "SEMANTIC"


class FlagCategory(StrEnum):
    RED_FLAG = "RED_FLAG"
    INTEGRITY = "INTEGRITY"
    DUPLICATE = "DUPLICATE"
    ANOMALY = "ANOMALY"
    LINK = "LINK"
    MODEL = "MODEL"


class FlagStatus(StrEnum):
    OPEN = "OPEN"
    CONFIRMED = "CONFIRMED"
    DISMISSED = "DISMISSED"


class RecommendationStatus(StrEnum):
    FAST_TRACK_APPROVE = "FAST_TRACK_APPROVE"
    REQUIRES_REVIEW = "REQUIRES_REVIEW"
    REQUEST_MORE_INFO = "REQUEST_MORE_INFO"
    REFER_TO_INVESTIGATION = "REFER_TO_INVESTIGATION"
    LIKELY_NOT_COVERED = "LIKELY_NOT_COVERED"


class DecisionType(StrEnum):
    APPROVE = "APPROVE"
    DECLINE = "DECLINE"
    REQUEST_INFO = "REQUEST_INFO"
    REFER_TO_INVESTIGATION = "REFER_TO_INVESTIGATION"
    ESCALATE = "ESCALATE"


# Which officer decision "agrees" with which recommendation (used for override tracking and calibration).
# REQUIRES_REVIEW implies the claim is expected to be payable once a human has verified the open points.
RECOMMENDATION_IMPLIES: dict[RecommendationStatus, set[DecisionType]] = {
    RecommendationStatus.FAST_TRACK_APPROVE: {DecisionType.APPROVE},
    RecommendationStatus.REQUIRES_REVIEW: {DecisionType.APPROVE},
    RecommendationStatus.REQUEST_MORE_INFO: {DecisionType.REQUEST_INFO},
    RecommendationStatus.REFER_TO_INVESTIGATION: {DecisionType.REFER_TO_INVESTIGATION},
    RecommendationStatus.LIKELY_NOT_COVERED: {DecisionType.DECLINE},
}


class DecisionStatus(StrEnum):
    FINAL = "FINAL"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"  # signed off by supervisor / committee
    REJECTED = "REJECTED"  # sent back by supervisor / committee
    SUPERSEDED = "SUPERSEDED"


class DamageSeverity(StrEnum):
    MINOR = "MINOR"
    MODERATE = "MODERATE"
    SEVERE = "SEVERE"


DAMAGE_SEVERITY_RANK = {DamageSeverity.MINOR: 1, DamageSeverity.MODERATE: 2, DamageSeverity.SEVERE: 3}


class RepairAction(StrEnum):
    REPAINT = "REPAINT"
    REPAIR = "REPAIR"
    REPLACE = "REPLACE"


class DamageType(StrEnum):
    DENT = "DENT"
    SCRATCH = "SCRATCH"
    CRACK = "CRACK"
    SHATTERED_GLASS = "SHATTERED_GLASS"
    BROKEN_LAMP = "BROKEN_LAMP"
    TEAR = "TEAR"


class DamageSource(StrEnum):
    MODEL = "MODEL"
    DEMO = "DEMO"
    OFFICER = "OFFICER"
    SURVEYOR = "SURVEYOR"


class FieldStatus(StrEnum):
    EXTRACTED = "EXTRACTED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    ACCEPTED = "ACCEPTED"
    CORRECTED = "CORRECTED"
    MISSING = "MISSING"


HUMAN_FIELD_STATUSES = {FieldStatus.ACCEPTED, FieldStatus.CORRECTED}


class FieldSource(StrEnum):
    RULES = "RULES"
    LLM = "LLM"
    RULES_LLM_AGREE = "RULES_LLM_AGREE"
    OFFICER = "OFFICER"


class PipelineStatus(StrEnum):
    IDLE = "IDLE"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"


class JobKind(StrEnum):
    INTAKE = "INTAKE"  # fast path after upload: render, quality, OCR, classify, checklist
    TRIAGE = "TRIAGE"  # full pipeline after submission / new evidence / officer corrections
    CORE_PUSH = "CORE_PUSH"  # push final decision to the core policy system
    WEBHOOK = "WEBHOOK"  # deliver one webhook


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class SIUStatus(StrEnum):
    OPEN = "OPEN"
    INVESTIGATING = "INVESTIGATING"
    CONFIRMED_FRAUD = "CONFIRMED_FRAUD"
    CONFIRMED_LEAKAGE = "CONFIRMED_LEAKAGE"
    CLEARED = "CLEARED"


SIU_CLOSED = {SIUStatus.CONFIRMED_FRAUD, SIUStatus.CONFIRMED_LEAKAGE, SIUStatus.CLEARED}


class ConfigKind(StrEnum):
    RULE = "RULE"
    CHECKLIST = "CHECKLIST"
    SETTINGS = "SETTINGS"


class ConfigStatus(StrEnum):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    ARCHIVED = "ARCHIVED"


class MessageKind(StrEnum):
    MISSING_DOCUMENTS = "MISSING_DOCUMENTS"
    RETAKE_REQUEST = "RETAKE_REQUEST"
    STATUS_UPDATE = "STATUS_UPDATE"
    DECLINE_EXPLANATION = "DECLINE_EXPLANATION"


class MessageStatus(StrEnum):
    DRAFT = "DRAFT"
    SENT = "SENT"
    DISCARDED = "DISCARDED"


class SurveyStatus(StrEnum):
    ASSIGNED = "ASSIGNED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
