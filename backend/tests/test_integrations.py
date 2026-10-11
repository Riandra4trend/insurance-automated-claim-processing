"""LLM gateway, webhooks and core-system client against mocked HTTP endpoints."""
import hashlib
import hmac
import json

import httpx
import pytest
from pydantic import BaseModel
from sqlalchemy import select

from app.config import LLMRoute, Settings
from app.core_system import client as core
from app.db import session_scope
from app.llm.gateway import LLMGateway, LLMInvalidOutput, LLMUnavailable
from app.llm.privacy import PrivacyGateBlocked
from app.models import Policy, WebhookDelivery, WebhookSubscription
from app.services import webhooks


class Out(BaseModel):
    answer: str


def _gateway(handler, **settings) -> LLMGateway:
    s = Settings(_env_file=None, llm_enabled=True, llm_base_url="http://llm.test/v1",
                 llm_routes={"narrative": LLMRoute(model="m", tier="paid"), "extraction": LLMRoute(model="m", tier="free")}, **settings)
    gw = LLMGateway(s)
    gw._client = httpx.Client(transport=httpx.MockTransport(handler))
    return gw


def _reply(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_gateway_validates_and_retries_once():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append(body)
        assert body["response_format"]["type"] == "json_schema"
        return _reply("not json") if len(calls) == 1 else _reply('```json\n{"answer": "ok"}\n```')

    result = _gateway(handler).structured("narrative", "sys", "user", Out, "REAL")
    assert result.data.answer == "ok" and result.attempts == 2
    assert calls[1]["messages"][-1]["role"] == "user" and "did not validate" in calls[1]["messages"][-1]["content"]


def test_gateway_routes_to_human_after_second_invalid_output():
    with pytest.raises(LLMInvalidOutput):
        _gateway(lambda r: _reply('{"wrong": 1}')).structured("narrative", "s", "u", Out, "REAL")


def test_gateway_downgrades_when_json_schema_unsupported():
    formats = []

    def handler(request: httpx.Request) -> httpx.Response:
        fmt = json.loads(request.content)["response_format"]["type"]
        formats.append(fmt)
        return httpx.Response(400, json={"error": "unsupported"}) if fmt == "json_schema" else _reply('{"answer": "x"}')

    assert _gateway(handler).structured("narrative", "s", "u", Out, "REAL").data.answer == "x"
    assert formats == ["json_schema", "json_object"]


def test_gateway_outage_and_privacy_gate():
    with pytest.raises(LLMUnavailable):
        _gateway(lambda r: httpx.Response(503)).structured("narrative", "s", "u", Out, "REAL")
    with pytest.raises(PrivacyGateBlocked):  # free-tier route + real personal data
        _gateway(lambda r: _reply('{"answer": "x"}')).structured("extraction", "s", "u", Out, "REAL")
    assert _gateway(lambda r: _reply('{"answer": "x"}')).structured("extraction", "s", "u", Out, "SYNTHETIC").data.answer == "x"


def test_webhook_delivery_is_signed_and_retried(client, monkeypatch):
    seen = {}

    def fake_post(url, content, headers, timeout):
        seen.update(url=url, content=content, headers=headers)
        return httpx.Response(500) if "fail" in url else httpx.Response(204)

    monkeypatch.setattr(webhooks.httpx, "post", fake_post)
    with session_scope() as db:
        ok_sub = WebhookSubscription(name="ok", url="http://core.test/hook", secret="topsecret-topsecret", events=["claim.decided"])
        bad_sub = WebhookSubscription(name="bad", url="http://core.test/fail", secret="topsecret-topsecret", events=["claim.decided"])
        db.add_all([ok_sub, bad_sub])
        db.flush()
        ok = WebhookDelivery(subscription_id=ok_sub.id, event="claim.decided", payload={"claim": {"claim_number": "X"}})
        bad = WebhookDelivery(subscription_id=bad_sub.id, event="claim.decided", payload={"claim": {"claim_number": "X"}})
        db.add_all([ok, bad])
        db.flush()
        webhooks.deliver(db, ok.id)
        assert ok.status == "DELIVERED"
        t, v1 = (part.split("=", 1)[1] for part in seen["headers"]["X-Claims-Signature"].split(","))
        expected = hmac.new(b"topsecret-topsecret", f"{t}.".encode() + seen["content"], hashlib.sha256).hexdigest()
        assert hmac.compare_digest(v1, expected)
        with pytest.raises(RuntimeError):  # raising makes the job queue retry with backoff
            webhooks.deliver(db, bad.id)
        assert bad.status == "RETRYING" and bad.attempts == 1 and bad.last_status_code == 500
        ok_sub.active = bad_sub.active = False


def test_core_system_http_client_fetch_404_and_outage(client, monkeypatch):
    policy_json = {"policy_number": "CORE-0001", "insured_name": "ANDI", "coverage_type": "COMPREHENSIVE", "period_start": "2026-01-01",
                   "period_end": "2027-01-01", "sum_insured": 150_000_000, "extensions": ["TPL"],
                   "vehicles": [{"plate": "B 1 AA", "chassis_number": "MHKA1BA3JMK000001", "make": "toyota", "model": "avanza", "year": 2020}]}
    state = {"down": False}

    def handler(request: httpx.Request) -> httpx.Response:
        if state["down"]:
            return httpx.Response(503)
        if request.url.path.endswith("/policies/CORE-0001"):
            assert request.headers["X-API-Key"] == "k"
            return httpx.Response(200, json=policy_json)
        if request.url.path.endswith("/policies/CORE-0001/claims"):
            return httpx.Response(200, json=[{"claim_number": "OLD-1", "incident_date": "2026-03-01", "status": "PAID"}])
        return httpx.Response(404)

    real_client = httpx.Client
    monkeypatch.setattr(core.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(core.time, "sleep", lambda s: None)
    from app.config import get_settings

    s = get_settings()
    monkeypatch.setattr(s, "core_system_backend", "http")
    monkeypatch.setattr(s, "core_system_url", "http://core.test/api")
    monkeypatch.setattr(s, "core_system_api_key", "k")
    with session_scope() as db:
        fetched = core.fetch_policy(db, "core-0001")
        assert fetched.policy is not None and fetched.policy.source == "CORE" and fetched.history[0].claim_number == "OLD-1"
        assert fetched.policy.vehicles[0].make == "TOYOTA" and fetched.policy.vehicles[0].plate == "B 1 AA"
        assert core.fetch_policy(db, "NOPE-1").policy is None
        state["down"] = True
        cached = core.fetch_policy(db, "CORE-0001")
        assert cached.policy is not None and cached.from_cache and cached.error == "CORE_UNAVAILABLE"
        assert db.scalar(select(Policy).where(Policy.policy_number == "CORE-0001")) is not None
