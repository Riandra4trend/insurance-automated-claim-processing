"""Pipeline steps. Each step is idempotent (skips work already recorded in Page.steps_done / statuses) and runs
in its own transaction, so a retried job resumes where it stopped."""
from __future__ import annotations

import hashlib
import logging
import re
from typing import Any

import numpy as np
from rapidfuzz import fuzz
from sqlalchemy import select

from app.classify.classifier import classify_page, viewpoint_from_slot, viewpoint_zero_shot
from app.classify.splitter import PageRef, split_pages
from app.core_system.client import fetch_policy
from app.damage.detector import get_damage_model
from app.damage.taxonomy import PARTS
from app.db import utcnow
from app.enums import PHOTO_DOC_TYPES, DamageSource, FileStatus
from app.extract.rule_extractors import KTP_REDACT_LABELS
from app.extract.service import extract_document
from app.models import Claim, DamageFinding, Document, Page, UploadedFile
from app.normalize.plates import parse_plate
from app.ocr.engines import get_document_ocr
from app.ocr.pdf_text import extract_text_layer
from app.ocr.types import OcrLine, OcrResult
from app.pipeline.context import Ctx
from app.rules.runtime import get_rules
from app.services.checklist import evaluate_checklist
from app.storage import get_store
from app.vision.color import dominant_color
from app.vision.embedding import get_embedder
from app.vision.hashing import hamming, hamming_many, image_hashes
from app.vision.imageio import downscale, open_image, open_pdf, png_bytes, render_pdf_page
from app.vision.quality import assess_quality, readability_issue

log = logging.getLogger(__name__)
PHOTO_TYPES = {t.value for t in PHOTO_DOC_TYPES}
CLAIM_SPECIFIC_DOCS = {"CLAIM_FORM", "POLICE_REPORT", "REPAIR_ESTIMATE", "INVOICE", "KWITANSI"}
_VIN = re.compile(r"[A-HJ-NPR-Z0-9]{17}")
TEMPLATE_SLOTS = {"PLATE", "ODOMETER", "CHASSIS"}


def _mark(page: Page, *steps: str) -> None:
    page.steps_done = sorted(set(page.steps_done or []) | set(steps))


def _fingerprint(page: Page, img) -> None:
    page.phash, page.dhash, page.low_entropy = image_hashes(img)
    embedder = get_embedder()
    try:
        page.embedding = embedder.embed(img)
        page.embedding_model = embedder.name
    except Exception as exc:  # noqa: BLE001 - similarity search degrades to pHash only
        log.warning("embedding failed for page %s: %s", page.id, exc)


# ------------------------------------------------------------------------------------------------ ingest
def step_ingest(ctx: Ctx) -> dict[str, Any]:
    s = ctx.settings
    store = get_store()
    done = failed = 0
    for f in ctx.active_files():
        if f.status != FileStatus.RECEIVED:
            continue
        try:
            data = ctx.file_bytes(f)
            existing = {p.page_index: p for p in ctx.db.scalars(select(Page).where(Page.file_id == f.id))}
            if f.kind == "pdf":
                doc = open_pdf(data)
                try:
                    for idx in range(doc.page_count):
                        page = existing.get(idx)
                        if page is not None and "render" in (page.steps_done or []):
                            continue
                        pdf_page = doc.load_page(idx)
                        text = extract_text_layer(pdf_page)
                        img = render_pdf_page(pdf_page, s.render_dpi, s.render_max_side)
                        page = page or Page(claim_id=ctx.claim.id, file_id=f.id, page_index=idx)
                        ctx.db.add(page)
                        ctx.db.flush()
                        page.image_key = f"claims/{ctx.claim.id}/pages/{page.id}.png"
                        store.put(page.image_key, png_bytes(img), "image/png")
                        page.width, page.height = img.size
                        page.has_text_layer = text is not None
                        _fingerprint(page, img)
                        if text is not None:
                            page.ocr_engine, page.ocr_lines, page.ocr_text, page.ocr_confidence = text.engine, [l.to_dict() for l in text.lines], text.text, 1.0
                            page.readable = True
                            _mark(page, "ocr")
                        else:
                            q = assess_quality(img, "document").to_dict()
                            page.quality, page.needs_retake = q, q["needs_retake"]
                        _mark(page, "render")
                finally:
                    doc.close()
            else:
                img = downscale(open_image(data), s.render_max_side)
                page = existing.get(0) or Page(claim_id=ctx.claim.id, file_id=f.id, page_index=0)
                ctx.db.add(page)
                ctx.db.flush()
                page.image_key = f"claims/{ctx.claim.id}/pages/{page.id}.png"
                store.put(page.image_key, png_bytes(img), "image/png")
                page.width, page.height = img.size
                page.quality, page.needs_retake, page.exif = f.quality or {}, bool(f.needs_retake), f.exif or {}
                _fingerprint(page, img)
                _mark(page, "render")
            f.status = FileStatus.PROCESSED
            f.processed_at = utcnow()
            done += 1
        except Exception as exc:  # noqa: BLE001 - one broken file must not block the claim
            log.exception("ingest failed for file %s", f.id)
            f.status = FileStatus.FAILED
            f.processing_error = f"{exc.__class__.__name__}: {exc}"[:1000]
            failed += 1
    return {"files_processed": done, "files_failed": failed}


# ------------------------------------------------------------------------------------------------ OCR + classify
def _redact_ktp(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for line in lines:
        up = line["text"].upper()
        if any(re.sub(r"[^A-Z]", "", up).startswith(re.sub(r"[^A-Z]", "", lbl)) for lbl in KTP_REDACT_LABELS):
            label = line["text"].split(":")[0] if ":" in line["text"] else line["text"][:20]
            line = {**line, "text": f"{label.strip()} : [REDACTED]"}
        out.append(line)
    return out


def step_ocr_classify(ctx: Ctx) -> dict[str, Any]:
    files = {f.id: f for f in ctx.active_files()}
    engine = get_document_ocr()
    classified = 0
    for page in ctx.active_pages():
        if "render" not in (page.steps_done or []) or "classify" in (page.steps_done or []):
            continue
        f = files[page.file_id]
        img = ctx.page_image(page)
        if "ocr" not in (page.steps_done or []):
            try:
                ocr = engine.run(img)
            except Exception as exc:  # noqa: BLE001 - OCR outage: classify from the declared type, retry later on next run
                log.warning("OCR failed for page %s: %s", page.id, exc)
                ocr = OcrResult(engine="unavailable")
            page.ocr_engine = ocr.engine
            page.ocr_lines = [l.to_dict() for l in ocr.lines]
            page.ocr_text = ocr.text
            page.ocr_confidence = ocr.mean_conf
            if ocr.engine != "unavailable":
                _mark(page, "ocr")
        else:
            ocr = OcrResult(engine=page.ocr_engine or "stored", lines=[OcrLine.from_dict(d) for d in (page.ocr_lines or [])])
        if page.class_source == "officer":
            _mark(page, "classify")
            continue
        pc = classify_page(img, ocr, page.has_text_layer, f.declared_type, f.declared_slot)
        page.page_class, page.class_confidence, page.class_source, page.is_photo = pc.doc_type, pc.confidence, pc.source, pc.is_photo
        page.class_scores = {**pc.scores, "_declared_mismatch": pc.declared_mismatch}
        if pc.doc_type == "KTP" and page.ocr_lines:
            page.ocr_lines = _redact_ktp(page.ocr_lines)
            page.ocr_text = "\n".join(l["text"] for l in page.ocr_lines)
        if not pc.is_photo and not page.has_text_layer:
            issue = readability_issue(page.ocr_confidence, len(page.ocr_lines or []), True)
            q = dict(page.quality or {"issues": []})
            q["issues"] = [i for i in q.get("issues", []) if i["code"] != "QUALITY_UNREADABLE"]
            if issue is not None and ocr.engine != "unavailable":
                q["issues"].append({"code": issue.code, "severity": issue.severity, "value": issue.value, "threshold": issue.threshold})
                page.readable = False
            else:
                page.readable = True
            q["needs_retake"] = any(i["severity"] == "fail" for i in q["issues"])
            page.quality, page.needs_retake = q, q["needs_retake"]
        _mark(page, "classify")
        classified += 1
    return {"pages_classified": classified}


# ------------------------------------------------------------------------------------------------ split
def step_split(ctx: Ctx) -> dict[str, Any]:
    files = {f.id: f for f in ctx.active_files()}
    pages = [p for p in ctx.active_pages() if p.page_class]
    refs = [PageRef(p.id, p.file_id, p.page_index, p.page_class or "OTHER", p.class_confidence or 0.0, (p.ocr_text or "")[:4000],
                    files[p.file_id].declared_type) for p in pages]
    by_id = {p.id: p for p in pages}
    existing = {d.signature: d for d in ctx.db.scalars(select(Document).where(Document.claim_id == ctx.claim.id))}
    keep: set[str] = set()
    created = 0
    for group in split_pages(refs):
        doc_type = group[0].doc_type
        sig = hashlib.sha1((doc_type + "|" + ",".join(r.page_id for r in group)).encode()).hexdigest()
        doc = existing.get(sig)
        if doc is None:
            doc = Document(claim_id=ctx.claim.id, file_id=group[0].file_id, doc_type=doc_type, signature=sig,
                           classification_confidence=min(r.confidence for r in group), status="ACTIVE")
            ctx.db.add(doc)
            ctx.db.flush()
            created += 1
        elif doc.status == "INACTIVE":
            doc.status = "ACTIVE"
        keep.add(sig)
        for r in group:
            by_id[r.page_id].document_id = doc.id
    for sig, doc in existing.items():
        if sig not in keep and doc.status == "ACTIVE":
            doc.status = "INACTIVE"
    return {"documents": len(keep), "new_documents": created}


# ------------------------------------------------------------------------------------------------ in-claim duplicates
def step_duplicates(ctx: Ctx) -> dict[str, Any]:
    pages = [p for p in ctx.active_pages() if p.phash and not p.low_entropy]
    dups = 0
    for i, a in enumerate(pages):
        for b in pages[i + 1:]:
            if b.duplicate_of_page_id or b.file_id == a.file_id:
                continue
            if bool(a.is_photo) != bool(b.is_photo):
                continue
            dist = hamming(a.phash, b.phash)
            if dist is None:
                continue
            if a.is_photo and dist <= 2 and (hamming(a.dhash, b.dhash) or 99) <= 4:
                b.duplicate_of_page_id, b.duplicate_kind = a.id, "NEAR"
                dups += 1
            elif not a.is_photo and dist <= 4 and fuzz.ratio((a.ocr_text or "")[:3000], (b.ocr_text or "")[:3000]) >= 97:
                b.duplicate_of_page_id, b.duplicate_kind = a.id, "NEAR"
                dups += 1
    docs = ctx.active_documents()
    for d in docs:
        d_pages = [p for p in pages if p.document_id == d.id]
        if d_pages and all(p.duplicate_of_page_id for p in d_pages):
            d.status = "DUPLICATE"
            d.duplicate_of_document_id = next((p.document_id for p in pages if p.id == d_pages[0].duplicate_of_page_id), None)
    return {"duplicate_pages": dups}


def step_checklist(ctx: Ctx) -> dict[str, Any]:
    checklist = evaluate_checklist(ctx.db, ctx.claim)
    ctx.claim.checklist_status = checklist
    return checklist["summary"]


# ------------------------------------------------------------------------------------------------ policy
def step_policy(ctx: Ctx) -> dict[str, Any]:
    fetch = fetch_policy(ctx.db, ctx.claim.policy_number)
    ctx.claim.policy_id = fetch.policy.id if fetch.policy else None
    ctx.put_state("policy", {
        "found": fetch.policy is not None, "from_cache": fetch.from_cache, "error": fetch.error,
        "fetched_at": fetch.policy.fetched_at.isoformat() if fetch.policy and fetch.policy.fetched_at else None,
        "history": [{"claim_number": h.claim_number, "incident_date": h.incident_date.isoformat() if h.incident_date else None,
                     "status": h.status} for h in fetch.history],
    })
    if fetch.policy is not None:  # the policy schedule may now be satisfied by the core system
        ctx.claim.checklist_status = evaluate_checklist(ctx.db, ctx.claim)
    return {"policy_found": fetch.policy is not None, "from_cache": fetch.from_cache}


# ------------------------------------------------------------------------------------------------ extraction
def step_extract(ctx: Ctx) -> dict[str, Any]:
    n = 0
    for doc in ctx.active_documents():
        if doc.extraction_status != "PENDING":
            continue
        extract_document(ctx.db, ctx.claim, doc, ctx.today)
        n += 1
    return {"documents_extracted": n}


# ------------------------------------------------------------------------------------------------ damage
def _plate_from_lines(lines: list[dict[str, Any]]) -> tuple[str | None, float | None]:
    best: tuple[str, float] | None = None
    for line in lines or []:
        text = line["text"]
        if len(re.sub(r"\s", "", text)) > 12:
            continue
        plate = parse_plate(text)
        if plate is None or not plate.known_prefix or len(plate.number) < 1:
            continue
        score = float(line.get("conf", 0.5)) * (1 - 0.1 * plate.substitutions)
        if best is None or score > best[1]:
            best = (plate.display, round(score, 3))
    return best if best else (None, None)


def _chassis_from_lines(lines: list[dict[str, Any]]) -> str | None:
    for line in lines or []:
        compact = re.sub(r"[^A-Z0-9]", "", line["text"].upper()).translate(str.maketrans({"I": "1", "O": "0", "Q": "0"}))
        m = _VIN.search(compact)
        if m:
            return m.group(0)
    return None


def step_damage(ctx: Ctx) -> dict[str, Any]:
    files = {f.id: f for f in ctx.active_files()}
    model = get_damage_model(ctx.claim.data_class)
    rules = get_rules()
    ctx.put_state("damage_model", {"name": model.name, "version": model.version, "source": model.source} if model else None)
    analyzed = findings = 0
    for page in ctx.active_pages():
        if page.page_class not in PHOTO_TYPES or "damage" in (page.steps_done or []):
            continue
        f = files[page.file_id]
        img = ctx.page_image(page)
        analysis = None
        if model is not None:
            try:
                analysis = model.analyze(ctx.file_bytes(f), img)
            except Exception as exc:  # noqa: BLE001
                log.warning("damage model failed on page %s: %s", page.id, exc)
        if analysis is not None:
            analyzed += 1
            page.vehicle_detected, page.vehicle_bbox = analysis.vehicle_detected, analysis.vehicle_bbox
            if analysis.viewpoint:
                page.viewpoint, page.viewpoint_confidence, page.viewpoint_source = analysis.viewpoint, analysis.viewpoint_confidence, analysis.source.lower()
            for det in analysis.detections:
                group = PARTS.get(det.part, {}).get("group", "PANEL")
                sev, _ = rules.first(ctx.db, "severity", {"damage_type": det.damage_type, "part_group": group,
                                                          "area_ratio": det.area_ratio if det.area_ratio is not None else 0.1})
                ctx.db.add(DamageFinding(
                    claim_id=ctx.claim.id, page_id=page.id, part=det.part, damage_type=det.damage_type,
                    severity=sev.get("severity", "MODERATE"), repair_action=sev.get("action", "REPAIR"), confidence=det.confidence,
                    bbox=det.bbox, polygon=det.polygon, area_ratio=det.area_ratio,
                    source=DamageSource.DEMO if analysis.source == "DEMO" else DamageSource.MODEL, model_version=analysis.version,
                ))
                findings += 1
        if not page.viewpoint:
            zs = viewpoint_zero_shot(img)
            if zs and zs[1] >= 0.5:
                page.viewpoint, page.viewpoint_confidence, page.viewpoint_source = zs[0], zs[1], "siglip"
            elif viewpoint_from_slot(f.declared_slot):
                page.viewpoint, page.viewpoint_confidence, page.viewpoint_source = viewpoint_from_slot(f.declared_slot), 0.5, "declared"
        page.plate_text, page.plate_confidence = _plate_from_lines(page.ocr_lines or [])
        page.chassis_text = _chassis_from_lines(page.ocr_lines or []) if f.declared_slot in ("CHASSIS", None) else None
        if page.page_class == "DAMAGE_PHOTO" and f.declared_slot not in ("PLATE", "ODOMETER", "CHASSIS"):
            color, share = dominant_color(img, page.vehicle_bbox)
            page.dominant_color = color if share >= 0.2 else None
        _mark(page, "damage")
    return {"photos_analyzed": analyzed, "findings": findings, "model": model.name if model else None}


# ------------------------------------------------------------------------------------------------ evidence integrity
def _photo_candidates(ctx: Ctx) -> tuple[list[tuple[str, str, str, str | None]], np.ndarray]:
    rows = ctx.db.execute(select(Page.id, Page.claim_id, Page.phash, Page.dhash).join(UploadedFile, UploadedFile.id == Page.file_id).where(
        Page.claim_id != ctx.claim.id, Page.phash.is_not(None), Page.is_photo.is_(True), Page.low_entropy.is_(False),
        (UploadedFile.declared_slot.is_(None)) | (UploadedFile.declared_slot.not_in(list(TEMPLATE_SLOTS))))).all()
    if not rows:
        return [], np.zeros(0, dtype=np.uint64)
    return [(r[0], r[1], r[2], r[3]) for r in rows], np.array([int(r[2], 16) for r in rows], dtype=np.uint64)


def same_image(ctx: Ctx, page: Page, other_id: str, other_dhash: str | None, max_dhash: int = 12, min_cos: float = 0.9) -> bool:
    """Confirm a pHash candidate: gradient hash and (same-model) embedding must agree as well.

    Two different photos framed alike (same parking bay, same workshop booth) can share a pHash; a re-saved,
    lightly cropped copy of the same photo keeps all three signals close."""
    d = hamming(page.dhash, other_dhash)
    if d is None or d > max_dhash:
        return False
    if page.embedding is None or not page.embedding_model:
        return True
    other = ctx.db.get(Page, other_id)
    if other is None or other.embedding is None or other.embedding_model != page.embedding_model:
        return True
    a, b = np.asarray(page.embedding, dtype=np.float32), np.asarray(other.embedding, dtype=np.float32)
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9)) >= min_cos


def _embedding_matches(ctx: Ctx, page: Page, min_cos: float) -> list[tuple[str, str, float]]:
    if page.embedding is None or not page.embedding_model:
        return []
    db = ctx.db
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        from sqlalchemy import text

        rows = db.execute(text(
            "SELECT id, claim_id, 1 - (embedding <=> CAST(:v AS vector)) AS sim FROM pages "
            "WHERE claim_id != :cid AND embedding_model = :m AND is_photo AND embedding IS NOT NULL "
            "ORDER BY embedding <=> CAST(:v AS vector) LIMIT 5"),
            {"v": "[" + ",".join(f"{x:.6f}" for x in page.embedding) + "]", "cid": ctx.claim.id, "m": page.embedding_model}).all()
        return [(r[0], r[1], float(r[2])) for r in rows if float(r[2]) >= min_cos]
    rows = db.execute(select(Page.id, Page.claim_id, Page.embedding).where(
        Page.claim_id != ctx.claim.id, Page.embedding_model == page.embedding_model, Page.is_photo.is_(True),
        Page.embedding.is_not(None)).limit(20000)).all()
    if not rows:
        return []
    mat = np.asarray([r[2] for r in rows], dtype=np.float32)
    q = np.asarray(page.embedding, dtype=np.float32)
    sims = mat @ q / (np.linalg.norm(mat, axis=1) * np.linalg.norm(q) + 1e-9)
    return [(rows[i][0], rows[i][1], float(sims[i])) for i in np.argsort(-sims)[:5] if sims[i] >= min_cos]


def step_integrity(ctx: Ctx) -> dict[str, Any]:
    biz = ctx.business
    claim = ctx.claim
    files = {f.id: f for f in ctx.active_files()}
    pages = ctx.active_pages()
    from app.vision.metadata import haversine_km

    result: dict[str, Any] = {"photos": [], "reused_photos": [], "reused_docs": [], "edited": [], "missing_meta": 0}
    cand_meta, cand_hashes = _photo_candidates(ctx)
    claim_numbers: dict[str, str] = {}

    def claim_no(cid: str) -> str:
        if cid not in claim_numbers:
            c = ctx.db.get(Claim, cid)
            claim_numbers[cid] = c.claim_number if c else cid
        return claim_numbers[cid]

    for page in pages:
        if page.page_class not in PHOTO_TYPES:
            continue
        f = files[page.file_id]
        meta = page.exif or f.exif or {}
        if not meta.get("present"):
            result["missing_meta"] += 1
        taken = meta.get("datetime_original")
        gps = meta.get("gps")
        dist = None
        if gps and claim.incident_lat is not None and claim.incident_lon is not None and (page.page_class == "SCENE_PHOTO" or f.declared_slot == "SCENE"):
            dist = round(haversine_km(gps["lat"], gps["lon"], claim.incident_lat, claim.incident_lon), 1)
        result["photos"].append({"page_id": page.id, "taken": taken, "gps_km": dist, "slot": f.declared_slot})
        if meta.get("edited"):
            result["edited"].append({"page_id": page.id, "tool": meta.get("editing_tool")})
        # Plate, odometer and chassis close-ups look alike across vehicles; they are checked by OCR content instead.
        if page.phash and not page.low_entropy and cand_hashes.size and f.declared_slot not in TEMPLATE_SLOTS:
            dists = hamming_many(page.phash, cand_hashes)
            for idx in np.where(dists <= int(biz.get("photo_reuse_max_hamming", 8)))[0][:20]:
                pid, cid, _, other_dhash = cand_meta[int(idx)]
                if not same_image(ctx, page, pid, other_dhash):
                    continue
                result["reused_photos"].append({"page_id": page.id, "other_page_id": pid, "other_claim": claim_no(cid),
                                                "distance": int(dists[idx]), "method": "phash+dhash"})
        for pid, cid, sim in ([] if f.declared_slot in TEMPLATE_SLOTS else _embedding_matches(ctx, page, float(biz.get("embedding_reuse_min_cosine", 0.97)))):
            if not any(r["other_page_id"] == pid for r in result["reused_photos"]):
                result["reused_photos"].append({"page_id": page.id, "other_page_id": pid, "other_claim": claim_no(cid),
                                                "distance": round(1 - sim, 3), "method": "embedding"})

    # documents reused across claims (claim-specific documents, or anything from a different claimant)
    from app.models import Party

    me = ctx.db.get(Party, claim.claimant_party_id) if claim.claimant_party_id else None
    for doc in ctx.active_documents():
        if doc.doc_type in PHOTO_TYPES or doc.doc_type == "OTHER":
            continue
        f = files.get(doc.file_id)
        if f is None:
            continue
        others = ctx.db.execute(select(UploadedFile.claim_id).where(UploadedFile.sha256 == f.sha256, UploadedFile.claim_id != claim.id)).all()
        doc_pages = [p for p in pages if p.document_id == doc.id and p.phash and not p.low_entropy]
        near: set[str] = {r[0] for r in others}
        for p in doc_pages[:3]:
            rows = ctx.db.execute(select(Page.claim_id, Page.phash, Page.id).where(Page.claim_id != claim.id, Page.page_class == doc.doc_type,
                                                                                  Page.phash.is_not(None))).all()
            for cid, ph, other_pid in rows:
                if (hamming(p.phash, ph) or 99) <= int(biz.get("doc_reuse_max_hamming", 4)):
                    other = ctx.db.get(Page, other_pid)
                    if other is not None and fuzz.ratio((p.ocr_text or "")[:3000], (other.ocr_text or "")[:3000]) >= int(biz.get("doc_reuse_min_text_similarity", 95)):
                        near.add(cid)
        for cid in near:
            other_claim = ctx.db.get(Claim, cid)
            if other_claim is None:
                continue
            other_party = ctx.db.get(Party, other_claim.claimant_party_id) if other_claim.claimant_party_id else None
            same_person = bool(me and other_party and me.nik_hash and me.nik_hash == other_party.nik_hash)
            if doc.doc_type in CLAIM_SPECIFIC_DOCS or not same_person:
                result["reused_docs"].append({"document_id": doc.id, "doc_type": doc.doc_type, "other_claim": other_claim.claim_number,
                                              "same_claimant": same_person})
    ctx.put_state("integrity", result)
    return {"reused_photos": len(result["reused_photos"]), "reused_docs": len(result["reused_docs"]), "edited": len(result["edited"])}
