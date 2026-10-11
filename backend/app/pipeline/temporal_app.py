"""Temporal orchestration (PIPELINE_BACKEND=temporal): one workflow per claim run, one activity per step,
with Temporal's retries, timeouts and history giving per-step audit and replay.

Start the Temporal worker with:  python -m app.pipeline.temporal_app
The DB job queue remains the intake buffer; its worker starts workflows (workflow id = job id, so a job that is
retried does not start a second workflow).
"""
from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from temporalio import activity, workflow
from temporalio.client import Client
from temporalio.common import RetryPolicy, WorkflowIDReusePolicy
from temporalio.worker import Worker

from app.config import get_settings

log = logging.getLogger(__name__)

with workflow.unsafe.imports_passed_through():
    from app.enums import JobKind


@activity.defn(name="run_claim_pipeline")
def run_claim_pipeline_activity(claim_id: str, kind: str, trigger: str) -> dict:
    from app.pipeline.runner import run_pipeline

    return run_pipeline(claim_id, kind, trigger)


@activity.defn(name="mark_pipeline_failed")
def mark_failed_activity(claim_id: str, error: str) -> None:
    from app.pipeline.runner import mark_pipeline_failed

    mark_pipeline_failed(claim_id, error)


@workflow.defn(name="ClaimTriageWorkflow")
class ClaimTriageWorkflow:
    @workflow.run
    async def run(self, claim_id: str, kind: str, trigger: str) -> dict:
        try:
            return await workflow.execute_activity(
                run_claim_pipeline_activity, args=[claim_id, kind, trigger],
                start_to_close_timeout=timedelta(minutes=15),
                retry_policy=RetryPolicy(initial_interval=timedelta(seconds=10), backoff_coefficient=2.0,
                                         maximum_interval=timedelta(minutes=10), maximum_attempts=5),
            )
        except Exception as exc:  # noqa: BLE001 - after the last retry hand the claim to a human
            await workflow.execute_activity(mark_failed_activity, args=[claim_id, str(exc)], start_to_close_timeout=timedelta(minutes=1))
            raise


def start_workflow(claim_id: str, kind: str, trigger: str, job_id: str) -> None:
    async def _start() -> None:
        s = get_settings()
        client = await Client.connect(s.temporal_address, namespace=s.temporal_namespace)
        await client.start_workflow(ClaimTriageWorkflow.run, args=[claim_id, kind or JobKind.TRIAGE, trigger], id=f"claim-run-{job_id}",
                                    task_queue=s.temporal_task_queue, id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE)

    try:
        asyncio.run(_start())
    except Exception as exc:  # noqa: BLE001
        if "already started" in str(exc).lower():
            return
        raise


async def _serve() -> None:
    s = get_settings()
    client = await Client.connect(s.temporal_address, namespace=s.temporal_namespace)
    with ThreadPoolExecutor(max_workers=max(2, s.worker_concurrency)) as pool:
        worker = Worker(client, task_queue=s.temporal_task_queue, workflows=[ClaimTriageWorkflow],
                        activities=[run_claim_pipeline_activity, mark_failed_activity], activity_executor=pool)
        log.info("Temporal worker listening on %s / %s", s.temporal_address, s.temporal_task_queue)
        await worker.run()


if __name__ == "__main__":
    from app.logging_setup import configure_logging
    from app.main import bootstrap

    configure_logging(get_settings().log_level)
    bootstrap()
    asyncio.run(_serve())
