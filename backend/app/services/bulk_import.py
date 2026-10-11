"""Bulk import of historical claims (CL-FR-91): anomaly baselines, reused-photo index, claim history, link graph.

Input: JSON Lines, one claim per line, optionally with a ZIP of photos referenced by relative path:
{"claim_number": "H-2025-0001", "policy_number": "MV-...", "claim_type": "MOTOR_OD", "incident_date": "2025-03-02",
 "reported_date": "2025-03-03", "outcome": "PAID|DECLINED|FRAUD|WITHDRAWN", "amount_paid": 12500000,
 "vehicle": {"make": "TOYOTA", "model": "AVANZA", "year": 2021, "plate": "B 1234 XYZ", "chassis_number": "..."},
 "region": "DKI JAKARTA", "workshop": "Bengkel Maju", "claimant": {"name": "...", "nik": "...", "phone": "...", "bank_account": "..."},
 "photos": ["2025-0001/front.jpg"]}
Bad lines are reported and skipped; good lines are imported.
"""
from __future__ import annotations

import io
import json
import logging
import zipfile
from datetime import date, datetime, time, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import new_id
from app.enums import Channel, ClaimStatus, FileStatus
from app.models import Claim, Page, UploadedFile, Vehicle
from app.normalize.plates import normalize_plate
from app.normalize.vehicle import normalize_chassis
from app.services.claims import upsert_party
from app.storage import get_store
from app.vision.embedding import get_embedder
from app.vision.hashing import image_hashes, sha256_bytes
from app.vision.imageio import downscale, open_image, png_bytes

log = logging.getLogger(__name__)
MAX_LINES = 200_000


def import_historical(db: Session, jsonl: bytes, photos_zip: bytes | None = None, principal=None) -> dict[str, Any]:
    archive = zipfile.ZipFile(io.BytesIO(photos_zip)) if photos_zip else None
    names = set(archive.namelist()) if archive else set()
    embedder = get_embedder()
    store = get_store()
    imported = skipped = photos = 0
    errors: list[dict[str, Any]] = []
    for lineno, raw in enumerate(jsonl.decode("utf-8-sig").splitlines(), start=1):
        if lineno > MAX_LINES:
            errors.append({"line": lineno, "error": f"file truncated at {MAX_LINES} lines"})
            break
        if not raw.strip():
            continue
        try:
            rec = json.loads(raw)
            number = str(rec["claim_number"]).strip()
            incident = date.fromisoformat(rec["incident_date"])
            if db.scalar(select(Claim.id).where(Claim.claim_number == number)):
                skipped += 1
                continue
            with db.begin_nested():
                party = upsert_party(db, rec.get("claimant") or {"name": "UNKNOWN"})
                v = rec.get("vehicle") or {}
                vehicle = None
                if v.get("chassis_number") or v.get("plate"):
                    vehicle = Vehicle(plate=normalize_plate(v.get("plate")), chassis_number=normalize_chassis(v.get("chassis_number")),
                                      make=(v.get("make") or "").upper() or None, model=(v.get("model") or "").upper() or None, year=v.get("year"))
                    db.add(vehicle)
                    db.flush()
                reported = date.fromisoformat(rec.get("reported_date") or rec["incident_date"])
                claim = Claim(
                    claim_number=number, claim_type=rec.get("claim_type") or "MOTOR_OD", status=ClaimStatus.CLOSED, channel=Channel.BULK_IMPORT,
                    data_class=rec.get("data_class") or "REAL", policy_number=rec.get("policy_number"), incident_date=incident,
                    incident_region=rec.get("region"), workshop_name=rec.get("workshop"), claimant_party_id=party.id,
                    vehicle_id=vehicle.id if vehicle else None, is_historical=True, historical_outcome=(rec.get("outcome") or "").upper() or None,
                    historical_amount=rec.get("amount_paid") or rec.get("amount_claimed"),
                    historical_meta={"make": v.get("make"), "model": v.get("model"), "year": v.get("year"), "region": rec.get("region"),
                                     "workshop": rec.get("workshop"), "amount_claimed": rec.get("amount_claimed")},
                    submitted_at=datetime.combine(reported, time(9, 0), tzinfo=timezone.utc),
                    closed_at=datetime.combine(reported, time(9, 0), tzinfo=timezone.utc),
                )
                db.add(claim)
                db.flush()
                for path in rec.get("photos") or []:
                    if path not in names:
                        errors.append({"line": lineno, "error": f"photo not in archive: {path}"})
                        continue
                    data = archive.read(path)
                    img = downscale(open_image(data), 1024)
                    fid = new_id()
                    f = UploadedFile(id=fid, claim_id=claim.id, original_filename=path.rsplit("/", 1)[-1], content_type="image/jpeg", kind="jpeg",
                                     size_bytes=len(data), sha256=sha256_bytes(data), storage_key=f"historical/{claim.id}/{fid}.png",
                                     status=FileStatus.PROCESSED, declared_type="DAMAGE_PHOTO")
                    store.put(f.storage_key, png_bytes(img), "image/png")
                    db.add(f)
                    db.flush()  # the page row references the file row
                    ph, dh, low = image_hashes(img)
                    page = Page(claim_id=claim.id, file_id=fid, page_index=0, image_key=f.storage_key, width=img.width, height=img.height,
                                is_photo=True, page_class="DAMAGE_PHOTO", class_source="import", phash=ph, dhash=dh, low_entropy=low,
                                steps_done=["render", "fingerprint"])
                    try:
                        page.embedding, page.embedding_model = embedder.embed(img), embedder.name
                    except Exception:  # noqa: BLE001
                        pass
                    db.add(page)
                    photos += 1
            imported += 1
        except Exception as exc:  # noqa: BLE001 - report and continue
            errors.append({"line": lineno, "error": f"{exc.__class__.__name__}: {exc}"[:300]})
    if principal is not None:
        from app.services.audit import audit

        audit(db, principal, "BULK_IMPORT", details={"imported": imported, "skipped": skipped, "photos": photos, "errors": len(errors)})
    return {"imported": imported, "skipped_existing": skipped, "photos_indexed": photos, "errors": errors[:200], "error_count": len(errors)}
