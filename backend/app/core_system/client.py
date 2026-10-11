"""Core policy system client.

* local - the `policies` table *is* the (mock) core system; used in development and demos.
* http  - REST: GET /policies/{no}, GET /policies/{no}/claims, POST /claims/{claim_no}/decision. Policies are
          cached locally; when the core system is unreachable the cached copy is used and the claim gets an
          information check (COV_POLICY_FROM_CACHE) instead of failing.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import utcnow
from app.models import Policy, Vehicle
from app.normalize.plates import normalize_plate
from app.normalize.vehicle import normalize_chassis
from app.security.crypto import digits_only, get_crypto

log = logging.getLogger(__name__)


class CoreSystemUnavailable(Exception):
    pass


@dataclass
class HistoryItem:
    claim_number: str
    incident_date: date | None
    status: str | None = None
    paid_amount: int | None = None
    policy_number: str | None = None
    chassis_number: str | None = None
    source: str = "CORE"


@dataclass
class PolicyFetch:
    policy: Policy | None
    from_cache: bool = False
    error: str | None = None
    history: list[HistoryItem] = field(default_factory=list)


def normalize_policy_number(value: str | None) -> str | None:
    if not value:
        return None
    return re.sub(r"\s+", "", value.strip().upper()) or None


def _d(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    return datetime.fromisoformat(str(value)[:10]).date()


class HttpCoreClient:
    def __init__(self, base_url: str, api_key: str | None, timeout: float):
        self.base = base_url.rstrip("/")
        self.headers = {"X-API-Key": api_key} if api_key else {}
        self.client = httpx.Client(timeout=timeout)

    def _request(self, method: str, path: str, **kw) -> httpx.Response:
        last: Exception | None = None
        for attempt in range(3):
            try:
                resp = self.client.request(method, self.base + path, headers=self.headers, **kw)
                if resp.status_code >= 500:
                    raise CoreSystemUnavailable(f"HTTP {resp.status_code}")
                return resp
            except (httpx.HTTPError, CoreSystemUnavailable) as exc:
                last = exc
                time.sleep(0.5 * (2**attempt))
        raise CoreSystemUnavailable(str(last))

    def fetch_policy(self, number: str) -> dict[str, Any] | None:
        resp = self._request("GET", f"/policies/{number}")
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.json()

    def claim_history(self, number: str) -> list[HistoryItem]:
        resp = self._request("GET", f"/policies/{number}/claims")
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        return [HistoryItem(claim_number=str(c.get("claim_number")), incident_date=_d(c.get("incident_date")), status=c.get("status"),
                            paid_amount=c.get("paid_amount"), policy_number=number, chassis_number=c.get("chassis_number"))
                for c in resp.json() or []]

    def push_decision(self, claim_number: str, payload: dict[str, Any]) -> None:
        resp = self._request("POST", f"/claims/{claim_number}/decision", json=payload)
        if resp.status_code >= 400:
            raise CoreSystemUnavailable(f"core system rejected decision: HTTP {resp.status_code}")


def upsert_policy(db: Session, data: dict[str, Any], source: str) -> Policy:
    number = normalize_policy_number(data["policy_number"])
    policy = db.scalar(select(Policy).where(Policy.policy_number == number))
    if policy is None:
        policy = Policy(policy_number=number)
        db.add(policy)
    crypto = get_crypto()
    policy.insured_name = data.get("insured_name") or ""
    policy.insured_kind = data.get("insured_kind") or "PERSON"
    policy.insured_nik_hash = crypto.blind_index(digits_only(data.get("insured_nik")), "nik") if data.get("insured_nik") else data.get("insured_nik_hash")
    policy.insured_phone_hash = crypto.blind_index(digits_only(data.get("insured_phone")), "phone") if data.get("insured_phone") else None
    policy.coverage_type = data.get("coverage_type") or "COMPREHENSIVE"
    policy.period_start = _d(data["period_start"])
    policy.period_end = _d(data["period_end"])
    policy.original_inception_date = _d(data.get("original_inception_date"))
    policy.sum_insured = int(data.get("sum_insured") or 0)
    policy.deductible_amount = data.get("deductible_amount")
    policy.deductible_rules = data.get("deductible_rules") or {}
    policy.extensions = list(data.get("extensions") or [])
    policy.tpl_limit = data.get("tpl_limit")
    policy.notification_deadline_days = data.get("notification_deadline_days")
    policy.status = data.get("status") or "ACTIVE"
    policy.endorsements = data.get("endorsements") or []
    policy.branch = data.get("branch")
    policy.source = source
    policy.fetched_at = utcnow()
    db.flush()
    existing = {v.chassis_number or v.plate: v for v in policy.vehicles}
    for v in data.get("vehicles") or []:
        chassis = normalize_chassis(v.get("chassis_number"))
        key = chassis or normalize_plate(v.get("plate"))
        vehicle = existing.get(key)
        if vehicle is None:
            vehicle = Vehicle(policy_id=policy.id)
            db.add(vehicle)
            policy.vehicles.append(vehicle)
        vehicle.plate = normalize_plate(v.get("plate"))
        vehicle.chassis_number = chassis
        vehicle.engine_number = v.get("engine_number")
        vehicle.make = (v.get("make") or "").upper() or None
        vehicle.model = (v.get("model") or "").upper() or None
        vehicle.year = v.get("year")
        vehicle.color = v.get("color")
        vehicle.category = v.get("category") or "CAR"
        vehicle.cc = v.get("cc")
        vehicle.market_value = v.get("market_value")
        vehicle.usage = v.get("usage") or "PRIVATE"
    db.flush()
    return policy


def fetch_policy(db: Session, policy_number: str | None) -> PolicyFetch:
    number = normalize_policy_number(policy_number)
    if not number:
        return PolicyFetch(None)
    s = get_settings()
    cached = db.scalar(select(Policy).where(Policy.policy_number == number))
    if s.core_system_backend == "local" or not s.core_system_url:
        return PolicyFetch(cached)
    client = HttpCoreClient(s.core_system_url, s.core_system_api_key, s.core_system_timeout_seconds)
    try:
        data = client.fetch_policy(number)
        history = client.claim_history(number) if data else []
    except CoreSystemUnavailable as exc:
        log.warning("core system unavailable for policy fetch: %s", exc)
        return PolicyFetch(cached, from_cache=cached is not None, error="CORE_UNAVAILABLE")
    if data is None:
        return PolicyFetch(None)
    return PolicyFetch(upsert_policy(db, data, "CORE"), history=history)


def push_decision(claim_number: str, payload: dict[str, Any]) -> None:
    s = get_settings()
    if s.core_system_backend == "local" or not s.core_system_url:
        log.info("decision for %s recorded (local core system mock)", claim_number)
        return
    HttpCoreClient(s.core_system_url, s.core_system_api_key, s.core_system_timeout_seconds).push_decision(claim_number, payload)
