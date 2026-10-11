"""Run a claim through the pipeline: each step in its own transaction, timings and errors recorded per run."""
from __future__ import annotations

import logging
import time
import traceback
from collections.abc import Callable
from typing import Any

from app.config import get_settings
from app.db import session_scope, utcnow
from app.enums import FINAL_CLAIM_STATUSES, ClaimStatus, JobKind, PipelineStatus
from app.models import Claim, PipelineRun
from app.pipeline import assess, steps
from app.pipeline.context import Ctx
from app.services import config_store
from app.services.claim_state import set_status

log = logging.getLogger(__name__)

Step = Callable[[Ctx], dict[str, Any]]
INTAKE_STEPS: list[tuple[str, Step]] = [
    ("ingest", steps.step_ingest),
    ("ocr_classify", steps.step_ocr_classify),
    ("split", steps.step_split),
    ("duplicates", steps.step_duplicates),
    ("checklist", steps.step_checklist),
]
TRIAGE_STEPS: list[tuple[str, Step]] = INTAKE_STEPS + [
    ("policy", steps.step_policy),
    ("extract", steps.step_extract),
    ("damage", steps.step_damage),
    ("integrity", steps.step_integrity),
    ("assess", assess.step_assess),
    ("notify", assess.step_notify),
]


class SkipRun(Exception):
    pass


def _start(claim_id: str, kind: str, trigger: str) -> str:
    with session_scope() as db:
        claim = db.get(Claim, claim_id)
        if claim is None:
            raise SkipRun("claim not found")
        if claim.status in FINAL_CLAIM_STATUSES:
            raise SkipRun(f"claim is {claim.status}")
        if kind == JobKind.TRIAGE and claim.status == ClaimStatus.DRAFT:
            kind = JobKind.INTAKE  # not submitted yet: only refresh the live checklist
        run = PipelineRun(claim_id=claim.id, kind=kind, trigger=trigger, status="RUNNING")
        db.add(run)
        db.flush()
        claim.last_run_id = run.id
        claim.pipeline_status = PipelineStatus.RUNNING
        if kind == JobKind.TRIAGE and claim.status in (ClaimStatus.SUBMITTED, ClaimStatus.AWAITING_DOCUMENTS, ClaimStatus.INFO_REQUESTED):
            set_status(db, claim, ClaimStatus.PROCESSING, None, f"pipeline: {trigger}")
        return run.id


def run_pipeline(claim_id: str, kind: str = JobKind.TRIAGE, trigger: str = "manual") -> dict[str, Any]:
    started = time.monotonic()
    try:
        run_id = _start(claim_id, kind, trigger)
    except SkipRun as exc:
        log.info("pipeline skipped for %s: %s", claim_id, exc)
        return {"skipped": str(exc)}
    with session_scope() as db:
        kind = db.get(PipelineRun, run_id).kind
    plan = TRIAGE_STEPS if kind == JobKind.TRIAGE else INTAKE_STEPS
    results: dict[str, Any] = {}
    for name, fn in plan:
        t0 = time.monotonic()
        try:
            with session_scope() as db:
                claim = db.get(Claim, claim_id)
                run = db.get(PipelineRun, run_id)
                ctx = Ctx(db=db, claim=claim, run=run, settings=get_settings(), business=config_store.business_settings(db), kind=kind)
                out = fn(ctx) or {}
                run.steps = list(run.steps or []) + [{"name": name, "status": "DONE", "ms": int((time.monotonic() - t0) * 1000), "detail": out}]
            results[name] = out
        except Exception as exc:
            log.exception("pipeline step %s failed for claim %s", name, claim_id)
            with session_scope() as db:
                run = db.get(PipelineRun, run_id)
                run.steps = list(run.steps or []) + [{"name": name, "status": "FAILED", "ms": int((time.monotonic() - t0) * 1000),
                                                      "error": f"{exc.__class__.__name__}: {exc}"[:500]}]
                run.status, run.error, run.finished_at = "FAILED", traceback.format_exc()[-4000:], utcnow()
                run.duration_ms = int((time.monotonic() - started) * 1000)
                claim = db.get(Claim, claim_id)
                claim.pipeline_error = f"{name}: {exc.__class__.__name__}: {exc}"[:1000]
            raise
    with session_scope() as db:
        run = db.get(PipelineRun, run_id)
        run.status, run.finished_at = "DONE", utcnow()
        run.duration_ms = int((time.monotonic() - started) * 1000)
        claim = db.get(Claim, claim_id)
        if claim.pipeline_status == PipelineStatus.RUNNING:
            claim.pipeline_status = PipelineStatus.DONE
    log.info("pipeline %s for %s finished in %.1fs", kind, claim_id, time.monotonic() - started)
    return results


def mark_pipeline_failed(claim_id: str, error: str) -> None:
    """After the last retry: hand the claim to a human instead of leaving it stuck in PROCESSING."""
    with session_scope() as db:
        claim = db.get(Claim, claim_id)
        if claim is None:
            return
        claim.pipeline_status = PipelineStatus.FAILED
        claim.pipeline_error = error[:1000]
        if claim.status in (ClaimStatus.PROCESSING, ClaimStatus.SUBMITTED):
            claim.queue = "MANUAL"
            claim.recommendation_status = None
            set_status(db, claim, ClaimStatus.TRIAGED, None, "automated processing failed - manual handling")
