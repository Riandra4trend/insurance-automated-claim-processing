from __future__ import annotations

from fastapi import Request
from sqlalchemy.orm import Session

from app.enums import ClaimStatus, JobKind
from app.models import Claim
from app.pipeline.jobs import enqueue


def client_ip(request: Request) -> str | None:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()[:64]
    return request.client.host if request.client else None


def schedule_pipeline(db: Session, claim: Claim, trigger: str, priority: int = 0) -> None:
    """Draft claims only refresh the live checklist (INTAKE); submitted claims get a full triage run."""
    kind = JobKind.INTAKE if claim.status == ClaimStatus.DRAFT else JobKind.TRIAGE
    enqueue(db, kind, claim.id, payload={"triggers": [trigger]}, priority=priority + (5 if kind == JobKind.INTAKE else 0))


def limit_offset(limit: int, offset: int) -> tuple[int, int]:
    return max(1, min(limit, 200)), max(0, offset)
