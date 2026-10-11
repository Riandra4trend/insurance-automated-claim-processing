"""Prompts and output schemas for each LLM step. Each prompt has a 50-case evaluation set (ml/eval)."""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel, Field, create_model

from app.extract.lines import Line
from app.extract.specs import spec_for

PROMPT_VERSIONS = {"extraction": "extract-v1", "contradiction": "contradict-v1", "narrative": "narrative-v1", "message_draft": "message-v1"}

# ------------------------------------------------------------------------------------------- extraction
EXTRACTION_SYSTEM = (
    "You extract fields from Indonesian motor-insurance claim documents that were parsed by OCR. "
    "Return JSON that matches the schema exactly. For each field return 'value' exactly as printed (null when the "
    "field is not on the document) and 'lines': the ids of the OCR lines that contain the value. Never guess, never "
    "compute values that are not printed, never translate. Do not output religion, marital status, ethnicity or "
    "occupation even if printed."
)


class FieldOut(BaseModel):
    value: str | None = None
    lines: list[str] = Field(default_factory=list)


class LineItemOut(BaseModel):
    description: str
    qty: float | None = None
    unit_price: str | None = None
    total: str | None = None
    lines: list[str] = Field(default_factory=list)


@lru_cache
def extraction_model(doc_type: str) -> type[BaseModel]:
    fields: dict[str, Any] = {}
    for spec in spec_for(doc_type):
        if spec.kind == "line_items":
            fields[spec.name] = (list[LineItemOut], Field(default_factory=list))
        else:
            fields[spec.name] = (FieldOut, Field(default_factory=FieldOut))
    return create_model(f"{doc_type.title().replace('_', '')}Extraction", **fields)


def extraction_prompt(doc_type: str, lines: list[Line], max_lines: int = 400) -> str:
    field_desc = "\n".join(f"- {s.name}: {s.description or s.kind}" for s in spec_for(doc_type))
    body = "\n".join(f"[{l.uid}] {l.text}" for l in lines[:max_lines])
    return f"Document type: {doc_type}\nFields to extract:\n{field_desc}\n\nOCR lines:\n{body}"


# ------------------------------------------------------------------------------------------- contradictions
CONTRADICTION_SYSTEM = (
    "You review an insurance claim for internal contradictions that deterministic rules may have missed: e.g. a "
    "narrative saying the car was parked while the police report describes a moving collision, times of day that "
    "conflict, a workshop estimate for a different vehicle. Only report contradictions supported by the provided "
    "data; quote the fields involved. Return an empty list when there are none. Write each description in Bahasa "
    "Indonesia and English. You never decide coverage or payment."
)


class Contradiction(BaseModel):
    description_id: str = Field(min_length=5, max_length=400)
    description_en: str = Field(min_length=5, max_length=400)
    fields: list[str] = Field(default_factory=list)
    severity: Literal["LOW", "MEDIUM", "HIGH"] = "MEDIUM"


class ContradictionOut(BaseModel):
    contradictions: list[Contradiction] = Field(default_factory=list, max_length=10)


def contradiction_prompt(payload: dict[str, Any]) -> str:
    return "Claim data (JSON):\n" + json.dumps(payload, ensure_ascii=False, default=str, indent=1)


# ------------------------------------------------------------------------------------------- narrative
NARRATIVE_SYSTEM = (
    "You write the explanation shown to a claims officer next to a recommendation that was already decided by rules "
    "and scores. Do not change, soften or contradict the recommendation status, amounts or confidence. Explain in "
    "3-5 short sentences why the claim got this recommendation, citing the given reasons, and end with the next step. "
    "Write one version in Bahasa Indonesia (narrative_id) and one in English (narrative_en). No personal data."
)


class NarrativeOut(BaseModel):
    narrative_id: str = Field(min_length=20, max_length=1500)
    narrative_en: str = Field(min_length=20, max_length=1500)


def narrative_prompt(findings: dict[str, Any]) -> str:
    return "Structured findings (JSON):\n" + json.dumps(findings, ensure_ascii=False, default=str, indent=1)


# ------------------------------------------------------------------------------------------- customer messages
MESSAGE_SYSTEM = (
    "You draft a short, polite message from an Indonesian insurer to a policyholder about their motor claim. Use the "
    "facts given only; do not promise payment or outcomes; do not mention fraud checks or investigations. Provide "
    "Bahasa Indonesia and English versions. A claims officer reviews every draft before it is sent."
)


class MessageOut(BaseModel):
    subject_id: str = Field(min_length=3, max_length=150)
    subject_en: str = Field(min_length=3, max_length=150)
    body_id: str = Field(min_length=10, max_length=2000)
    body_en: str = Field(min_length=10, max_length=2000)


def message_prompt(facts: dict[str, Any]) -> str:
    return "Message facts (JSON):\n" + json.dumps(facts, ensure_ascii=False, default=str, indent=1)
