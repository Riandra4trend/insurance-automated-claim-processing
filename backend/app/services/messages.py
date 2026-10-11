"""Customer message drafts (CL-FR-74): template or LLM, always reviewed by a human before sending."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.db import utcnow
from app.enums import MessageStatus
from app.i18n import CLAIM_STATUS_LABELS, MESSAGE_TEMPLATES, bilingual
from app.llm.gateway import LLMInvalidOutput, LLMUnavailable, get_gateway
from app.llm.privacy import PrivacyGateBlocked
from app.llm.prompts import MESSAGE_SYSTEM, MessageOut, message_prompt
from app.models import Claim, MessageDraft, Party
from app.services.audit import audit
from app.services.errors import Conflict, NotFound


def _items_text(items: list[Any], locale: str) -> str:
    lines = []
    for item in items:
        if isinstance(item, dict):
            lines.append("- " + str(item.get(locale) or item.get("en") or item))
        else:
            lines.append("- " + str(item))
    return "\n".join(lines) or "-"


def draft_message(db: Session, claim: Claim, kind: str, principal=None, items: list[Any] | None = None, note: str | None = None) -> MessageDraft:
    party = db.get(Party, claim.claimant_party_id) if claim.claimant_party_id else None
    name = party.name if party else "Nasabah"
    subject_t, body_t = MESSAGE_TEMPLATES[kind]
    subject = bilingual(subject_t, {"claim_number": claim.claim_number})
    body = {
        loc: bilingual(body_t, {"claim_number": claim.claim_number, "name": name, "items": _items_text(items or [], loc),
                                "status": CLAIM_STATUS_LABELS.get(claim.status, {}).get(loc, claim.status), "detail": note or ""})[loc]
        for loc in ("id", "en")
    }
    source = "TEMPLATE"
    gateway = get_gateway()
    if gateway.enabled():
        facts = {"kind": kind, "claim_number": claim.claim_number, "customer_name": name,
                 "status": CLAIM_STATUS_LABELS.get(claim.status, {}).get("en"), "items": [i.get("en") if isinstance(i, dict) else i for i in items or []],
                 "officer_note": note}
        try:
            out: MessageOut = gateway.structured("message_draft", MESSAGE_SYSTEM, message_prompt(facts), MessageOut, claim.data_class).data  # type: ignore[assignment]
            subject, body, source = {"id": out.subject_id, "en": out.subject_en}, {"id": out.body_id, "en": out.body_en}, "LLM"
        except (LLMUnavailable, LLMInvalidOutput, PrivacyGateBlocked):
            pass
    draft = MessageDraft(claim_id=claim.id, kind=kind, subject=subject, body=body, source=source, status=MessageStatus.DRAFT,
                         created_by_user_id=getattr(principal, "user_id", None))
    db.add(draft)
    db.flush()
    audit(db, principal, "MESSAGE_DRAFTED", claim_id=claim.id, entity_type="message", entity_id=draft.id, details={"kind": kind, "source": source})
    return draft


def send_message(db: Session, principal, draft: MessageDraft, subject: dict[str, str] | None = None, body: dict[str, str] | None = None) -> MessageDraft:
    if draft.status != MessageStatus.DRAFT:
        raise Conflict("NOT_A_DRAFT", "Only drafts can be sent")
    if subject:
        draft.subject = {**draft.subject, **subject}
    if body:
        draft.body = {**draft.body, **body}
    draft.status = MessageStatus.SENT
    draft.sent_at = utcnow()
    draft.sent_by_user_id = principal.user_id
    audit(db, principal, "MESSAGE_SENT", claim_id=draft.claim_id, entity_type="message", entity_id=draft.id, details={"kind": draft.kind})
    return draft


def discard_message(db: Session, principal, draft: MessageDraft) -> MessageDraft:
    if draft.status != MessageStatus.DRAFT:
        raise NotFound("NOT_A_DRAFT", "Draft not found")
    draft.status = MessageStatus.DISCARDED
    audit(db, principal, "MESSAGE_DISCARDED", claim_id=draft.claim_id, entity_type="message", entity_id=draft.id)
    return draft
