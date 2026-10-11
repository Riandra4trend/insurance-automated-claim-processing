"""Request bodies (responses are plain JSON built by app.api.views)."""
from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LoginIn(_Strict):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=200)


class RegisterIn(_Strict):
    username: str = Field(min_length=3, max_length=60, pattern=r"^[a-zA-Z0-9._-]+$")
    password: str = Field(min_length=8, max_length=200)
    full_name: str = Field(min_length=2, max_length=200)
    policy_number: str = Field(min_length=3, max_length=60)
    nik: str = Field(min_length=16, max_length=20)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class PartyIn(_Strict):
    name: str | None = Field(default=None, max_length=200)
    nik: str | None = Field(default=None, max_length=20)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=200)
    address: str | None = Field(default=None, max_length=500)
    birth_date: date | None = None
    bank_name: str | None = Field(default=None, max_length=80)
    bank_account: str | None = Field(default=None, max_length=30)
    bank_account_holder: str | None = Field(default=None, max_length=200)

    @field_validator("nik")
    @classmethod
    def _nik(cls, v: str | None) -> str | None:
        if v is not None and len("".join(ch for ch in v if ch.isdigit())) != 16:
            raise ValueError("NIK must have 16 digits")
        return v


class ClaimIn(_Strict):
    claim_type: Literal["MOTOR_OD", "MOTOR_TL", "MOTOR_TPL", "HEALTH"]
    policy_number: str | None = Field(default=None, max_length=60)
    incident_date: date | None = None
    incident_time: str | None = Field(default=None, max_length=10)
    incident_location: str | None = Field(default=None, max_length=500)
    incident_lat: float | None = Field(default=None, ge=-90, le=90)
    incident_lon: float | None = Field(default=None, ge=-180, le=180)
    incident_region: str | None = Field(default=None, max_length=80)
    peril: str | None = None
    narrative: str | None = Field(default=None, max_length=5000)
    third_party_involved: bool = False
    driver_name: str | None = Field(default=None, max_length=200)
    workshop_name: str | None = Field(default=None, max_length=200)
    claimant: PartyIn | None = None
    owner_user_id: str | None = None
    data_class: Literal["REAL", "SYNTHETIC", "DEIDENTIFIED"] | None = None
    channel: Literal["PORTAL", "OFFICER", "WHATSAPP", "API"] | None = None


class ClaimPatch(_Strict):
    policy_number: str | None = Field(default=None, max_length=60)
    incident_date: date | None = None
    incident_time: str | None = Field(default=None, max_length=10)
    incident_location: str | None = Field(default=None, max_length=500)
    incident_lat: float | None = Field(default=None, ge=-90, le=90)
    incident_lon: float | None = Field(default=None, ge=-180, le=180)
    incident_region: str | None = Field(default=None, max_length=80)
    peril: str | None = None
    narrative: str | None = Field(default=None, max_length=5000)
    third_party_involved: bool | None = None
    driver_name: str | None = Field(default=None, max_length=200)
    workshop_name: str | None = Field(default=None, max_length=200)
    claimant: PartyIn | None = None


class WithdrawIn(_Strict):
    reason: str | None = Field(default=None, max_length=1000)


class FieldReviewIn(_Strict):
    action: Literal["accept", "correct"]
    value: Any = None
    note: str | None = Field(default=None, max_length=1000)


class ReclassifyIn(_Strict):
    doc_type: str


class DamageIn(_Strict):
    part: str
    damage_type: str
    severity: Literal["MINOR", "MODERATE", "SEVERE"] | None = None
    repair_action: Literal["REPAINT", "REPAIR", "REPLACE"] | None = None
    page_id: str | None = None
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)
    area_ratio: float | None = Field(default=None, ge=0, le=1)
    note: str | None = Field(default=None, max_length=1000)


class DamagePatch(_Strict):
    status: Literal["ACTIVE", "REJECTED"] | None = None
    severity: Literal["MINOR", "MODERATE", "SEVERE"] | None = None
    repair_action: Literal["REPAINT", "REPAIR", "REPLACE"] | None = None
    note: str | None = Field(default=None, max_length=1000)


class DecisionIn(_Strict):
    decision_type: Literal["APPROVE", "DECLINE", "REQUEST_INFO", "REFER_TO_INVESTIGATION", "ESCALATE"]
    reason_code: str = Field(min_length=2, max_length=60)
    notes: str | None = Field(default=None, max_length=4000)
    amount_approved: int | None = Field(default=None, ge=0)
    requested_items: list[str | dict[str, str]] | None = None  # plain text or {"id": ..., "en": ...}


class DecisionReviewIn(_Strict):
    approve: bool
    note: str | None = Field(default=None, max_length=4000)
    amount_override: int | None = Field(default=None, ge=0)


class AssignIn(_Strict):
    user_id: str | None = None


class FlagReviewIn(_Strict):
    status: Literal["CONFIRMED", "DISMISSED", "OPEN"]
    note: str | None = Field(default=None, max_length=2000)


class SiuCaseIn(_Strict):
    notes: str | None = Field(default=None, max_length=4000)


class SiuUpdateIn(_Strict):
    status: Literal["OPEN", "INVESTIGATING", "CONFIRMED_FRAUD", "CONFIRMED_LEAKAGE", "CLEARED"]
    outcome_note: str | None = Field(default=None, max_length=4000)
    leakage_amount: int | None = Field(default=None, ge=0)
    assigned_to_user_id: str | None = None


class MessageDraftIn(_Strict):
    kind: Literal["MISSING_DOCUMENTS", "RETAKE_REQUEST", "STATUS_UPDATE", "DECLINE_EXPLANATION"]
    items: list[str | dict[str, str]] | None = None
    note: str | None = Field(default=None, max_length=2000)


class MessageSendIn(_Strict):
    subject: dict[str, str] | None = None
    body: dict[str, str] | None = None


class SurveyIn(_Strict):
    surveyor_user_id: str | None = None
    reason: str = Field(default="LOW_DAMAGE_CONFIDENCE", max_length=60)
    due_hours: int = Field(default=48, ge=1, le=720)


class SurveyCompleteIn(_Strict):
    summary: str = Field(min_length=3, max_length=4000)
    estimated_cost: int | None = Field(default=None, ge=0)
    findings: list[DamageIn] = Field(default_factory=list)


class ConfigDraftIn(_Strict):
    content: dict[str, Any]
    notes: str | None = Field(default=None, max_length=2000)


class UserIn(_Strict):
    username: str = Field(min_length=3, max_length=60, pattern=r"^[a-zA-Z0-9._-]+$")
    full_name: str = Field(min_length=2, max_length=200)
    roles: list[Literal["policyholder", "officer", "supervisor", "committee", "siu", "surveyor", "admin"]]
    password: str | None = Field(default=None, min_length=8, max_length=200)
    authority_limit: int | None = Field(default=None, ge=0)
    branch: str | None = None
    region: str | None = None
    email: str | None = None
    max_open_claims: int = Field(default=40, ge=1, le=500)
    active: bool = True


class UserPatch(_Strict):
    full_name: str | None = None
    roles: list[Literal["policyholder", "officer", "supervisor", "committee", "siu", "surveyor", "admin"]] | None = None
    password: str | None = Field(default=None, min_length=8, max_length=200)
    authority_limit: int | None = Field(default=None, ge=0)
    clear_authority_limit: bool = False
    branch: str | None = None
    max_open_claims: int | None = Field(default=None, ge=1, le=500)
    active: bool | None = None


class PriceItemIn(_Strict):
    make: str = Field(min_length=1, max_length=60)
    model: str = Field(min_length=1, max_length=80)
    year_from: int = Field(default=1990, ge=1950, le=2100)
    year_to: int = Field(default=2100, ge=1950, le=2100)
    part: str
    price_low: int = Field(gt=0)
    price_high: int = Field(gt=0)


class LaborRateIn(_Strict):
    region: str = Field(min_length=2, max_length=80)
    rate_per_hour: int = Field(gt=0)
    paint_per_panel: int = Field(gt=0)


class WebhookIn(_Strict):
    name: str = Field(min_length=2, max_length=120)
    url: str = Field(pattern=r"^https?://", max_length=500)
    secret: str = Field(min_length=16, max_length=200)
    events: list[str] = Field(min_length=1)
    active: bool = True


class PolicyPush(BaseModel):
    """Core system pushes a policy (create / endorsement / renewal)."""

    model_config = ConfigDict(extra="allow")
    policy_number: str
    insured_name: str
    coverage_type: Literal["COMPREHENSIVE", "TLO"]
    period_start: date
    period_end: date
    sum_insured: int = Field(gt=0)
    vehicles: list[dict[str, Any]] = Field(default_factory=list)
