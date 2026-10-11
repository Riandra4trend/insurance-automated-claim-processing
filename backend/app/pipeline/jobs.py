"""Durable job queue in the database (works on SQLite and PostgreSQL).

* At most one RUNNING job per claim (steps of one claim never race).
* Leases: a crashed worker's job is re-queued when its lease expires.
* Exponential backoff between attempts; after max attempts the job is FAILED and the claim is flagged for manual
  processing - uploads keep being accepted meanwhile (queued intake).
* Duplicate INTAKE/TRIAGE requests for the same claim are coalesced.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import utcnow
from app.enums import JobKind, JobStatus, PipelineStatus
from app.models import Claim, Job

log = logging.getLogger(__name__)
PIPELINE_KINDS = {JobKind.INTAKE.value, JobKind.TRIAGE.value}


def enqueue(db: Session, kind: str, claim_id: str | None, *, payload: dict[str, Any] | None = None, priority: int = 0,
            max_attempts: int | None = None, delay_seconds: float = 0) -> Job:
    if claim_id and kind in PIPELINE_KINDS:
        queued = db.scalars(select(Job).where(Job.claim_id == claim_id, Job.status == JobStatus.QUEUED, Job.kind.in_(list(PIPELINE_KINDS)))).all()
        for job in queued:
            if job.kind == kind or job.kind == JobKind.TRIAGE:
                job.priority = max(job.priority, priority)
                trig = set((job.payload or {}).get("triggers", [])) | set((payload or {}).get("triggers", []))
                job.payload = {**(job.payload or {}), "triggers": sorted(trig)}
                return job
            if kind == JobKind.TRIAGE and job.kind == JobKind.INTAKE:
                job.status = JobStatus.CANCELLED  # the triage run covers intake
        claim = db.get(Claim, claim_id)
        if claim is not None and claim.pipeline_status != PipelineStatus.RUNNING:
            claim.pipeline_status = PipelineStatus.QUEUED
    job = Job(kind=kind, claim_id=claim_id, payload=payload or {}, priority=priority,
              max_attempts=max_attempts or get_settings().job_max_attempts,
              run_after=utcnow() + timedelta(seconds=delay_seconds))
    db.add(job)
    db.flush()
    return job


def claim_next(db: Session, worker_id: str, kinds: list[str] | None = None) -> Job | None:
    now = utcnow()
    running_claims = select(Job.claim_id).where(Job.status == JobStatus.RUNNING, Job.claim_id.is_not(None))
    q = (select(Job.id).where(Job.status == JobStatus.QUEUED, Job.run_after <= now,
                              (Job.claim_id.is_(None)) | (Job.claim_id.not_in(running_claims)))
         .order_by(Job.priority.desc(), Job.created_at).limit(5))
    if kinds:
        q = q.where(Job.kind.in_(kinds))
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        q = q.with_for_update(skip_locked=True)
    for job_id in db.scalars(q).all():
        lease = now + timedelta(seconds=get_settings().job_lease_seconds)
        res = db.execute(update(Job).where(and_(Job.id == job_id, Job.status == JobStatus.QUEUED))
                         .values(status=JobStatus.RUNNING, locked_by=worker_id, locked_until=lease, started_at=now, attempts=Job.attempts + 1))
        if res.rowcount == 1:
            db.commit()
            return db.get(Job, job_id)
    db.commit()
    return None


def complete(db: Session, job: Job) -> None:
    job.status = JobStatus.DONE
    job.finished_at = utcnow()
    job.locked_by = None
    job.last_error = None


def fail(db: Session, job: Job, error: str) -> bool:
    """Returns True when the job will be retried."""
    job.last_error = error[:4000]
    job.locked_by = None
    if job.attempts < job.max_attempts:
        backoff = min(600, 10 * (2 ** (job.attempts - 1)))
        job.status = JobStatus.QUEUED
        job.run_after = utcnow() + timedelta(seconds=backoff)
        return True
    job.status = JobStatus.FAILED
    job.finished_at = utcnow()
    return False


def recover_stale(db: Session) -> int:
    res = db.execute(update(Job).where(Job.status == JobStatus.RUNNING, Job.locked_until < utcnow())
                     .values(status=JobStatus.QUEUED, locked_by=None, run_after=utcnow()))
    db.commit()
    if res.rowcount:
        log.warning("re-queued %d stale job(s) after lease expiry", res.rowcount)
    return res.rowcount
