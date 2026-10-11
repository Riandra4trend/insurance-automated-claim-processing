"""Privacy gate (blocking).

Gemini free tier: prompts may be used to improve Google's products -> only synthetic or de-identified documents,
never in production. Every step that sees KTP data, names, medical records or bank details must run on the
Gemini paid tier or self-hosted Qwen3.5. Steps marked "deidentified" receive only codes/amounts; their payload
is additionally scrubbed for personal-data patterns before leaving the process.
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

from app.enums import DataClass

if TYPE_CHECKING:  # pragma: no cover
    from app.config import LLMRoute, Settings

STEP_PRIVACY: dict[str, str] = {
    "extraction": "pii",  # parsed documents (KTP, SIM, bank book ...)
    "contradiction": "pii",  # extracted fields + narrative
    "narrative": "deidentified",  # structured findings: codes, amounts, scores
    "message_draft": "pii",  # customer name
}


class PrivacyGateBlocked(Exception):
    pass


def assert_allowed(step: str, route: "LLMRoute", settings: "Settings", data_class: str) -> None:
    sensitivity = STEP_PRIVACY.get(step, "pii")
    if route.tier in ("paid", "self_hosted"):
        return
    if settings.is_production:
        if sensitivity == "pii" or not settings.llm_allow_free_tier_non_pii:
            raise PrivacyGateBlocked(f"step '{step}' may not use free-tier model {route.model} in production")
        return
    if sensitivity == "pii" and data_class not in (DataClass.SYNTHETIC, DataClass.DEIDENTIFIED):
        raise PrivacyGateBlocked(
            f"step '{step}' sees personal data; free-tier model {route.model} is only allowed for synthetic or de-identified claims"
        )


def route_violations(settings: "Settings") -> list[str]:
    if not settings.llm_enabled:
        return []
    problems = []
    for step, sensitivity in STEP_PRIVACY.items():
        route = settings.llm_routes.get(step)
        if route is not None and route.tier == "free" and (sensitivity == "pii" or not settings.llm_allow_free_tier_non_pii):
            problems.append(f"LLM step '{step}' is routed to free-tier model {route.model} (privacy gate)")
    return problems


_SCRUB = [
    (re.compile(r"(?<!\d)\d{16}(?!\d)"), "[NIK]"),
    (re.compile(r"(?<![\d+])(?:\+?62|0)8\d{7,12}(?!\d)"), "[PHONE]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[EMAIL]"),
    (re.compile(r"(?<![\d.,])\d{10,15}(?![\d.,])"), "[ACCOUNT]"),
]


def scrub(text: str, names: list[str] | None = None) -> tuple[str, int]:
    """Remove personal-data patterns (and known names) from a payload bound for a de-identified step."""
    count = 0
    for rx, repl in _SCRUB:
        text, n = rx.subn(repl, text)
        count += n
    for name in names or []:
        if name and len(name) >= 3:
            text, n = re.subn(re.escape(name), "[NAME]", text, flags=re.IGNORECASE)
            count += n
    return text, count
