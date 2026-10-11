"""Outbound webhooks (CL-FR-90): HMAC-signed, retried with backoff by the job queue, delivery log kept."""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import utcnow
from app.models import Claim, Recommendation, WebhookDelivery, WebhookSubscription

EVENTS = ["claim.submitted", "claim.triaged", "claim.decision_pending", "claim.decided", "claim.info_requested", "claim.referred", "claim.withdrawn"]


def claim_payload(db: Session, claim: Claim, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    rec = db.scalar(select(Recommendation).where(Recommendation.claim_id == claim.id, Recommendation.is_current.is_(True)))
    return {
        "claim": {
            "id": claim.id, "claim_number": claim.claim_number, "status": claim.status, "claim_type": claim.claim_type,
            "policy_number": claim.policy_number, "incident_date": claim.incident_date.isoformat() if claim.incident_date else None,
            "approved_amount": claim.approved_amount,
        },
        "recommendation": {"status": rec.status, "confidence": rec.confidence, "net_payable": [rec.net_payable_low, rec.net_payable_high]} if rec else None,
        **(extra or {}),
    }


def emit(db: Session, event: str, claim: Claim, extra: dict[str, Any] | None = None) -> list[str]:
    """Create one delivery per matching subscription; returns delivery ids (the caller enqueues jobs)."""
    subs = db.scalars(select(WebhookSubscription).where(WebhookSubscription.active.is_(True))).all()
    ids = []
    payload = {"event": event, "occurred_at": utcnow().isoformat(), **claim_payload(db, claim, extra)}
    for sub in subs:
        if event in (sub.events or []) or "*" in (sub.events or []):
            d = WebhookDelivery(subscription_id=sub.id, event=event, payload=payload)
            db.add(d)
            db.flush()
            ids.append(d.id)
    if ids:
        from app.pipeline.jobs import enqueue

        for delivery_id in ids:
            enqueue(db, "WEBHOOK", None, payload={"delivery_id": delivery_id}, priority=-1, max_attempts=8)
    return ids


def sign(secret: str, timestamp: int, body: bytes) -> str:
    return hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


def deliver(db: Session, delivery_id: str) -> None:
    d = db.get(WebhookDelivery, delivery_id)
    if d is None or d.status == "DELIVERED":
        return
    sub = db.get(WebhookSubscription, d.subscription_id)
    if sub is None or not sub.active:
        d.status = "CANCELLED"
        return
    body = json.dumps(d.payload, separators=(",", ":"), default=str).encode()
    ts = int(time.time())
    headers = {"Content-Type": "application/json", "X-Claims-Event": d.event, "X-Claims-Delivery": d.id,
               "X-Claims-Signature": f"t={ts},v1={sign(sub.secret, ts, body)}"}
    d.attempts += 1
    try:
        resp = httpx.post(sub.url, content=body, headers=headers, timeout=get_settings().webhook_timeout_seconds)
        d.last_status_code = resp.status_code
        if 200 <= resp.status_code < 300:
            d.status = "DELIVERED"
            d.delivered_at = utcnow()
            d.last_error = None
            return
        d.last_error = f"HTTP {resp.status_code}"
    except httpx.HTTPError as exc:
        d.last_error = f"{exc.__class__.__name__}: {exc}"[:500]
    d.status = "RETRYING"
    raise RuntimeError(f"webhook delivery failed: {d.last_error}")
