"""OpenAI-compatible chat client with JSON-schema output, Pydantic validation and one retry.

Rules for every call (PRD): JSON response schema validated with Pydantic; invalid output retried once, then routed
to a human; Gemini explains but never decides; model ID comes from config.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.config import Settings, get_settings
from app.llm.privacy import assert_allowed

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class LLMUnavailable(Exception):
    """Gateway disabled, unreachable, rate limited or erroring: callers fall back to rules / templates."""


class LLMInvalidOutput(Exception):
    """Output failed schema validation twice: route the work to a human."""


@dataclass
class LLMResult:
    data: BaseModel
    model: str
    tier: str
    attempts: int
    latency_ms: int


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def _strip_fences(text: str) -> str:
    text = (text or "").strip()
    if text.startswith("```"):
        text = _FENCE.sub("", text).strip()
    return text


class LLMGateway:
    def __init__(self, settings: Settings):
        self.s = settings
        self._client = httpx.Client(timeout=settings.llm_timeout_seconds)

    def enabled(self) -> bool:
        return bool(self.s.llm_enabled)

    def route_info(self, step: str) -> dict[str, str] | None:
        route = self.s.llm_routes.get(step)
        return {"model": route.model, "tier": route.tier} if route else None

    def structured(self, step: str, system: str, user: str, schema: type[T], data_class: str) -> LLMResult:
        if not self.enabled():
            raise LLMUnavailable("LLM disabled")
        route = self.s.llm_routes.get(step)
        if route is None:
            raise LLMUnavailable(f"no route configured for step '{step}'")
        assert_allowed(step, route, self.s, data_class)  # raises PrivacyGateBlocked (never caught as "unavailable")

        json_schema = schema.model_json_schema()
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        response_format: dict = {"type": "json_schema", "json_schema": {"name": schema.__name__, "schema": json_schema}}
        headers = {"Authorization": f"Bearer {self.s.llm_api_key}"} if self.s.llm_api_key else {}
        url = self.s.llm_base_url.rstrip("/") + "/chat/completions"
        start = time.monotonic()
        last_error = ""
        downgraded = False
        attempt = 0
        while attempt < 2:
            attempt += 1
            payload = {"model": route.model, "messages": messages, "temperature": route.temperature,
                       "max_tokens": route.max_output_tokens, "response_format": response_format}
            try:
                resp = self._client.post(url, json=payload, headers=headers)
            except httpx.HTTPError as exc:
                raise LLMUnavailable(f"gateway unreachable: {exc.__class__.__name__}") from exc
            if resp.status_code == 400 and not downgraded:
                # provider without json_schema support: fall back to json_object + schema in the prompt
                downgraded = True
                attempt -= 1
                response_format = {"type": "json_object"}
                messages[0] = {"role": "system", "content": system + "\n\nReturn only JSON valid against this JSON Schema:\n" + json.dumps(json_schema)}
                continue
            if resp.status_code in (408, 429) or resp.status_code >= 500:
                raise LLMUnavailable(f"gateway returned HTTP {resp.status_code}")
            if resp.status_code >= 400:
                raise LLMUnavailable(f"gateway rejected request: HTTP {resp.status_code}")
            try:
                content = resp.json()["choices"][0]["message"]["content"] or ""
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                last_error = f"malformed gateway response: {exc}"
                continue
            try:
                data = schema.model_validate_json(_strip_fences(content))
                return LLMResult(data, route.model, route.tier, attempt, int((time.monotonic() - start) * 1000))
            except ValidationError as exc:
                last_error = str(exc)[:500]
                messages = messages + [
                    {"role": "assistant", "content": content[:4000]},
                    {"role": "user", "content": "That JSON did not validate against the schema: " + last_error[:300] + "\nReturn corrected JSON only."},
                ]
        raise LLMInvalidOutput(last_error or "invalid output")


_gateway: LLMGateway | None = None
_lock = threading.Lock()


def get_gateway() -> LLMGateway:
    global _gateway
    with _lock:
        if _gateway is None:
            _gateway = LLMGateway(get_settings())
    return _gateway


def reset_gateway() -> None:
    global _gateway
    _gateway = None
