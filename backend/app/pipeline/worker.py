"""Background worker: executes queued jobs, recovers stale leases, monitors SLAs.

Run embedded in the API process (EMBEDDED_WORKER=true, development) or standalone:
    python -m app.pipeline.worker
With PIPELINE_BACKEND=temporal the worker hands INTAKE/TRIAGE jobs to Temporal workflows instead.
"""
from __future__ import annotations

import logging
import os
import signal
import socket
import threading
import time

from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal, session_scope, utcnow
from app.enums import ClaimStatus, JobKind
from app.models import Claim, Decision, Job
from app.pipeline import jobs
from app.services.audit import audit

log = logging.getLogger(__name__)
SLA_ACTIVE = [ClaimStatus.TRIAGED, ClaimStatus.IN_REVIEW, ClaimStatus.PENDING_APPROVAL, ClaimStatus.REFERRED_TO_SIU]


def execute(job: Job) -> None:
    payload = job.payload or {}
    if job.kind in (JobKind.INTAKE, JobKind.TRIAGE):
        if get_settings().pipeline_backend == "temporal":
            from app.pipeline.temporal_app import start_workflow

            start_workflow(job.claim_id, job.kind, ",".join(payload.get("triggers", [])) or job.kind.lower(), job.id)
            return
        from app.pipeline.runner import run_pipeline

        run_pipeline(job.claim_id, job.kind, ",".join(payload.get("triggers", [])) or job.kind.lower())
    elif job.kind == JobKind.WEBHOOK:
        from app.services.webhooks import deliver

        with session_scope() as db:
            deliver(db, payload["delivery_id"])
    elif job.kind == JobKind.CORE_PUSH:
        from app.core_system.client import push_decision

        with session_scope() as db:
            decision = db.get(Decision, payload["decision_id"])
            claim = db.get(Claim, job.claim_id)
            if decision is None or claim is None:
                return
            body = {"claim_number": claim.claim_number, "policy_number": claim.policy_number, "decision": decision.decision_type,
                    "status": decision.status, "amount": decision.amount_approved, "reason_code": decision.reason_code,
                    "decided_at": (decision.approved_at or decision.created_at).isoformat()}
        push_decision(claim.claim_number, body)
    else:
        raise ValueError(f"unknown job kind {job.kind}")


def run_one(worker_id: str) -> bool:
    db = SessionLocal()
    try:
        job = jobs.claim_next(db, worker_id)
        if job is None:
            return False
        job_id, kind, claim_id = job.id, job.kind, job.claim_id
    finally:
        db.close()
    try:
        with session_scope() as db:
            job = db.get(Job, job_id)
        execute(job)
        with session_scope() as db:
            jobs.complete(db, db.get(Job, job_id))
    except Exception as exc:  # noqa: BLE001
        with session_scope() as db:
            job = db.get(Job, job_id)
            retry = jobs.fail(db, job, f"{exc.__class__.__name__}: {exc}")
        log.warning("job %s (%s) failed%s: %s", job_id, kind, " - will retry" if retry else " permanently", exc)
        if not retry and kind in (JobKind.INTAKE, JobKind.TRIAGE) and claim_id:
            from app.pipeline.runner import mark_pipeline_failed

            mark_pipeline_failed(claim_id, str(exc))
    return True


def sla_sweep() -> int:
    """Mark breached SLAs once, boost priority, audit (escalation is visible in the supervisor dashboard)."""
    now = utcnow()
    with session_scope() as db:
        rows = db.scalars(select(Claim).where(Claim.status.in_([s.value for s in SLA_ACTIVE]), Claim.sla_due_at.is_not(None),
                                              Claim.sla_due_at < now, Claim.sla_paused_at.is_(None), Claim.sla_breached.is_(False))).all()
        for claim in rows:
            claim.sla_breached = True
            claim.priority_score = (claim.priority_score or 0) + 30
            audit(db, None, "SLA_BREACHED", claim_id=claim.id, entity_type="claim", entity_id=claim.id,
                  details={"due": claim.sla_due_at.isoformat(), "queue": claim.queue})
        return len(rows)


class Worker:
    def __init__(self, concurrency: int | None = None):
        s = get_settings()
        self.concurrency = 1 if s.is_sqlite else (concurrency or s.worker_concurrency)
        self.stop_event = threading.Event()
        self.threads: list[threading.Thread] = []
        self.id_prefix = f"{socket.gethostname()}:{os.getpid()}"

    def _loop(self, n: int) -> None:
        worker_id = f"{self.id_prefix}:{n}"
        poll = get_settings().worker_poll_interval_seconds
        last_maint = 0.0
        while not self.stop_event.is_set():
            try:
                if n == 0 and time.time() - last_maint > 60:
                    with session_scope() as db:
                        jobs.recover_stale(db)
                    sla_sweep()
                    last_maint = time.time()
                if not run_one(worker_id):
                    self.stop_event.wait(poll)
            except Exception:  # noqa: BLE001 - keep the worker alive (e.g. database restart)
                log.exception("worker loop error")
                self.stop_event.wait(5)

    def start(self) -> None:
        for n in range(self.concurrency):
            t = threading.Thread(target=self._loop, args=(n,), name=f"claims-worker-{n}", daemon=True)
            t.start()
            self.threads.append(t)
        log.info("worker started with %d thread(s)", self.concurrency)

    def stop(self, timeout: float = 10) -> None:
        self.stop_event.set()
        for t in self.threads:
            t.join(timeout)


def drain(max_jobs: int = 1000) -> int:
    """Run queued jobs synchronously until the queue is empty (tests, demo loader, CLI)."""
    n = 0
    while n < max_jobs and run_one("drain"):
        n += 1
    return n


def main() -> None:
    from app.logging_setup import configure_logging
    from app.main import bootstrap

    s = get_settings()
    configure_logging(s.log_level)
    bootstrap()
    worker = Worker()
    worker.start()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    while not stop.is_set():
        stop.wait(1)
    worker.stop()


if __name__ == "__main__":
    main()
