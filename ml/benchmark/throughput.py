"""Week-4 benchmark (PRD NFR): triage latency p95 for a ~20-page claim and claims/day per worker.

Creates N synthetic claims (scenario A shape: 6 documents + 8 photos, ~20 pages), runs the pipeline and reports
latency percentiles and extrapolated throughput. Run against the target hardware with the production model
configuration (OCR_ENGINE, DAMAGE_BACKEND, LLM routes) to validate "2,000 claims/day on the pilot GPU budget".

    DATA_DIR=.bench python ml/benchmark/throughput.py --claims 20 --workers 4
"""
from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import common  # noqa: E402,F401


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--claims", type=int, default=10)
    ap.add_argument("--workers", type=int, default=4, help="parallel workers assumed for the claims/day extrapolation")
    args = ap.parse_args()

    from sqlalchemy import select

    from app.db import session_scope
    from app.demo.scenarios import build
    from app.main import bootstrap
    from app.models import Claim, Page, PipelineRun, User
    from app.pipeline.runner import run_pipeline
    from app.security.auth import principal_for_user
    from app.services import claims as claim_svc
    from app.services.uploads import accept_upload

    bootstrap()
    scenario = build()[0][0]  # scenario A
    latencies, pages = [], []
    for i in range(args.claims):
        with session_scope() as db:
            officer = principal_for_user(db.scalar(select(User).where(User.username == "officer")))
            claim = claim_svc.create_claim(db, officer, dict(scenario.claim, data_class="SYNTHETIC", narrative=f"[BENCH {i}] {scenario.claim['narrative']}",
                                                             claimant={"name": "BENCHMARK NASABAH"}))
            for name, data, dtype, slot in scenario.bundle.files:
                accept_upload(db, officer, claim, name, data, dtype, slot)
            claim_svc.submit_claim(db, officer, claim)
            cid = claim.id
        t0 = time.monotonic()
        run_pipeline(cid, "TRIAGE", "benchmark")
        latencies.append(time.monotonic() - t0)
        with session_scope() as db:
            pages.append(len(db.scalars(select(Page.id).where(Page.claim_id == cid)).all()))
            run = db.get(PipelineRun, db.get(Claim, cid).last_run_id)
            slowest = sorted(run.steps, key=lambda s: -s["ms"])[:3]
        print(f"claim {i + 1}/{args.claims}: {latencies[-1]:.1f}s, {pages[-1]} pages; slowest steps {[(s['name'], s['ms']) for s in slowest]}")
    p50 = statistics.median(latencies)
    p95 = sorted(latencies)[max(0, int(round(0.95 * len(latencies))) - 1)]
    per_day = int(args.workers * 86_400 / p50)
    print(f"\npages/claim median {statistics.median(pages)} | latency p50 {p50:.1f}s p95 {p95:.1f}s | "
          f"~{per_day} claims/day with {args.workers} workers (PRD: <= 300s p95, 2,000/day)")


if __name__ == "__main__":
    main()
