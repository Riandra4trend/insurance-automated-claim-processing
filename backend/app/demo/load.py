"""Load the demo: historical claims + five scenario claims, processed through the full pipeline.

    python -m app.demo.load            # create demo claims (idempotent per scenario)
    python -m app.demo.load --export DIR   # also write the scenario files to DIR (to try uploads in the portal)
"""
from __future__ import annotations

import argparse
import logging
from datetime import date
from pathlib import Path

from sqlalchemy import select

from app.config import get_settings
from app.db import session_scope
from app.demo.scenarios import build
from app.logging_setup import configure_logging
from app.main import bootstrap
from app.models import Claim, User
from app.pipeline.jobs import enqueue
from app.pipeline.worker import drain
from app.security.auth import principal_for_user
from app.services import claims as claim_svc
from app.services.bulk_import import import_historical
from app.services.uploads import accept_upload

log = logging.getLogger("demo")


def load(export_dir: Path | None = None, today: date | None = None) -> list[dict]:
    if get_settings().is_production:
        raise SystemExit("the demo loader is disabled in production")
    bootstrap()
    scenarios, jsonl, photos = build(today)
    with session_scope() as db:
        admin = principal_for_user(db.scalar(select(User).where(User.username == "admin")))
        result = import_historical(db, jsonl, photos, admin)
        log.info("historical claims: %s", {k: v for k, v in result.items() if k != "errors"})
    summary = []
    for sc in scenarios:
        with session_scope() as db:
            synthetic = db.scalars(select(Claim).where(Claim.data_class == "SYNTHETIC", Claim.is_historical.is_(False)))
            existing = next((c for c in synthetic if (c.historical_meta or {}).get("demo_scenario") == sc.key), None)
            if existing is not None:
                summary.append({"scenario": sc.key, "claim_number": existing.claim_number, "expected": sc.expected,
                                "actual": existing.recommendation_status, "status": existing.status, "note": "already loaded"})
                continue
            officer = principal_for_user(db.scalar(select(User).where(User.username == "officer")))
            owner = db.scalar(select(User).where(User.username == sc.customer)) if sc.customer else None
            payload = dict(sc.claim, data_class="SYNTHETIC")
            if owner is not None:
                payload["owner_user_id"] = owner.id
                if "claimant" not in payload:
                    from app.models import Party

                    party = db.get(Party, owner.party_id) if owner.party_id else None
                    payload["claimant"] = {"name": party.name if party else owner.full_name.upper()}
            claim = claim_svc.create_claim(db, officer, payload)
            claim.historical_meta = {"demo_scenario": sc.key}  # idempotency marker, not shown to customers
            for name, data, dtype, slot in sc.bundle.files:
                accept_upload(db, officer, claim, name, data, dtype, slot)
            if sc.submit:
                claim_svc.submit_claim(db, officer, claim)
            enqueue(db, "TRIAGE", claim.id, payload={"triggers": ["demo"]})
            claim_id = claim.id
        drain()
        with session_scope() as db:
            claim = db.get(Claim, claim_id)
            summary.append({"scenario": sc.key, "claim_number": claim.claim_number, "expected": sc.expected,
                            "actual": claim.recommendation_status, "status": claim.status,
                            "confidence": claim.recommendation_confidence, "fraud_score": claim.fraud_score,
                            "net_payable": [claim.net_payable_low, claim.net_payable_high]})
        if export_dir:
            target = export_dir / f"scenario_{sc.key}"
            target.mkdir(parents=True, exist_ok=True)
            for name, data, _t, _s in sc.bundle.files:
                (target / name).write_bytes(data)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, default=None, help="write scenario files to this directory")
    args = parser.parse_args()
    configure_logging(get_settings().log_level)
    rows = load(args.export)
    print(f"\n{'scenario':<9}{'claim':<18}{'expected':<26}{'actual':<26}{'status':<20}")
    for r in rows:
        ok = "OK " if r["expected"] == r["actual"] else "!! "
        print(f"{ok}{r['scenario']:<6}{r['claim_number']:<18}{r['expected']:<26}{str(r['actual']):<26}{r['status']:<20}")


if __name__ == "__main__":
    main()
