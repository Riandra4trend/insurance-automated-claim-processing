"""Claims: intake (portal / officer-assisted / API), uploads, live status, media."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.common import client_ip, limit_offset, schedule_pipeline
from app.api.schemas import ClaimIn, ClaimPatch, WithdrawIn
from app.api.views import claim_detail, claim_summary, customer_status, customer_summary, file_view, user_names
from app.config import get_settings
from app.db import get_db
from app.enums import Role
from app.models import Claim, Page, Party, UploadedFile, User
from app.security.auth import STAFF, Principal, get_principal, principal_for_user, require
from app.security.signing import verify_media_signature
from app.services import claims as claim_svc
from app.services import uploads as upload_svc
from app.services import webhooks
from app.services.audit import audit
from app.services.checklist import evaluate_checklist
from app.services.decisions import open_claim_for_review
from app.storage import get_store

router = APIRouter(tags=["claims"])


@router.post("/claims", status_code=201)
def create_claim(body: ClaimIn, principal: Principal = Depends(require(Role.POLICYHOLDER, Role.OFFICER, Role.SUPERVISOR, Role.INTEGRATION, Role.ADMIN)),
                 db: Session = Depends(get_db)):
    claim = claim_svc.create_claim(db, principal, body.model_dump(exclude_none=True) | {"claimant": body.claimant.model_dump(exclude_none=True) if body.claimant else None})
    claim.checklist_status = evaluate_checklist(db, claim)
    db.commit()
    return customer_status(db, claim, principal) if not principal.is_staff else claim_detail(db, claim, principal)


@router.get("/claims")
def list_claims(
    principal: Principal = Depends(get_principal), db: Session = Depends(get_db),
    q: str | None = Query(default=None, max_length=60), status_: str | None = Query(default=None, alias="status"),
    limit: int = 50, offset: int = 0,
):
    limit, offset = limit_offset(limit, offset)
    stmt = select(Claim).where(Claim.is_historical.is_(False))
    if not principal.is_staff:
        if not principal.has(Role.POLICYHOLDER):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "insufficient role")
        stmt = stmt.where(Claim.owner_user_id == principal.user_id)
    if status_:
        stmt = stmt.where(Claim.status.in_(status_.split(",")))
    if q:
        like = f"%{q.strip().upper()}%"
        stmt = stmt.where(or_(Claim.claim_number.like(like), Claim.policy_number.like(like),
                              Claim.claimant_party_id.in_(select(Party.id).where(Party.name.like(like)))))
    rows = db.scalars(stmt.order_by(Claim.created_at.desc()).limit(limit).offset(offset)).all()
    if not principal.is_staff:
        return {"items": [customer_summary(c) for c in rows], "limit": limit, "offset": offset}
    names = user_names(db, {c.assigned_to_user_id for c in rows})
    return {"items": [claim_summary(c, names) for c in rows], "limit": limit, "offset": offset}


@router.get("/claims/{claim_id}")
def get_claim(claim_id: str, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    claim = claim_svc.get_claim(db, claim_id)
    claim_svc.ensure_access(principal, claim)
    if not principal.is_staff:
        return customer_status(db, claim, principal)
    audit(db, principal, "VIEW_CLAIM", claim_id=claim.id, entity_type="claim", entity_id=claim.id)
    db.commit()
    return claim_detail(db, claim, principal)


@router.post("/claims/{claim_id}/open")
def open_claim(claim_id: str, principal: Principal = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    claim = claim_svc.get_claim(db, claim_id)
    open_claim_for_review(db, principal, claim)
    db.commit()
    return claim_detail(db, claim, principal)


@router.get("/claims/{claim_id}/status")
def claim_status(claim_id: str, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    claim = claim_svc.get_claim(db, claim_id)
    claim_svc.ensure_access(principal, claim)
    return customer_status(db, claim, principal)


@router.patch("/claims/{claim_id}")
def patch_claim(claim_id: str, body: ClaimPatch, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    claim = claim_svc.get_claim(db, claim_id)
    patch = body.model_dump(exclude_unset=True)
    if "claimant" in patch and patch["claimant"] is not None:
        patch["claimant"] = {k: v for k, v in patch["claimant"].items() if v is not None}
    claim_svc.update_claim(db, principal, claim, patch)
    if claim.status != "DRAFT":
        schedule_pipeline(db, claim, "claim_updated")
    else:
        claim.checklist_status = evaluate_checklist(db, claim)
    db.commit()
    return customer_status(db, claim, principal) if not principal.is_staff else claim_detail(db, claim, principal)


@router.post("/claims/{claim_id}/submit")
def submit(claim_id: str, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    claim = claim_svc.get_claim(db, claim_id)
    claim_svc.submit_claim(db, principal, claim)
    schedule_pipeline(db, claim, "submitted", priority=1)
    webhooks.emit(db, "claim.submitted", claim)
    db.commit()
    return customer_status(db, claim, principal)


@router.post("/claims/{claim_id}/withdraw")
def withdraw(claim_id: str, body: WithdrawIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    claim = claim_svc.get_claim(db, claim_id)
    claim_svc.withdraw_claim(db, principal, claim, body.reason)
    webhooks.emit(db, "claim.withdrawn", claim)
    db.commit()
    return customer_status(db, claim, principal)


@router.get("/claims/{claim_id}/checklist")
def checklist(claim_id: str, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    claim = claim_svc.get_claim(db, claim_id)
    claim_svc.ensure_access(principal, claim)
    return claim.checklist_status or evaluate_checklist(db, claim)


@router.post("/claims/{claim_id}/files", status_code=201)
async def upload_files(
    claim_id: str, request: Request,
    files: list[UploadFile] = File(...),
    declared_type: str | None = Form(default=None), declared_slot: str | None = Form(default=None),
    replaces_file_id: str | None = Form(default=None),
    principal: Principal = Depends(get_principal), db: Session = Depends(get_db),
):
    """Upload one or more files. Each file gets an instant quality verdict; processing is queued."""
    s = get_settings()
    claim = claim_svc.get_claim(db, claim_id)
    if len(files) > s.max_files_per_claim:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "too many files in one request")
    results = []
    accepted = 0
    for up in files:
        data = await up.read(s.max_file_mb * 1024 * 1024 + 1)
        try:
            out = upload_svc.accept_upload(db, principal, claim, up.filename, data, declared_type or None, declared_slot or None,
                                           replaces_file_id if len(files) == 1 else None)
            db.commit()
            accepted += 0 if out["duplicate"] else 1
            results.append({"ok": True, "duplicate": out["duplicate"], "file": file_view(out["file"], principal),
                            "quality_issues": out.get("quality_issues", []), "message": out.get("duplicate_message")})
        except Exception as exc:  # noqa: BLE001 - report per file; other files still count
            db.rollback()
            from app.services.errors import DomainError

            if isinstance(exc, DomainError):
                results.append({"ok": False, "filename": up.filename, "error": {"code": exc.code, "message": exc.message}})
            else:
                raise
    if accepted:
        schedule_pipeline(db, claim, "upload")
        if claim.status == "DRAFT":
            claim.checklist_status = evaluate_checklist(db, claim)
        db.commit()
    return {"results": results, "checklist": claim.checklist_status}


@router.delete("/claims/{claim_id}/files/{file_id}", status_code=204)
def delete_file(claim_id: str, file_id: str, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    claim = claim_svc.get_claim(db, claim_id)
    upload_svc.delete_file(db, principal, claim, file_id)
    schedule_pipeline(db, claim, "file_deleted")
    if claim.status == "DRAFT":
        claim.checklist_status = evaluate_checklist(db, claim)
    db.commit()
    return Response(status_code=204)


@router.post("/claims/{claim_id}/files/{file_id}/dismiss-retake")
def dismiss_retake(claim_id: str, file_id: str, note: str | None = None, principal: Principal = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    claim = claim_svc.get_claim(db, claim_id)
    upload_svc.dismiss_retake(db, principal, claim, file_id, note)
    schedule_pipeline(db, claim, "retake_dismissed")
    db.commit()
    return {"ok": True}


@router.get("/media/{kind}/{object_id}", tags=["media"])
def media(kind: str, object_id: str, request: Request, u: str, exp: int, sig: str, db: Session = Depends(get_db)):
    """Signed, short-lived URLs for <img>/<a> tags. Every view is audited for the signing user."""
    if kind not in ("page", "file") or not verify_media_signature(kind, object_id, u, exp, sig):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "invalid or expired link")
    user = db.get(User, u)
    if user is None or not user.active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "invalid or expired link")
    viewer = principal_for_user(user)
    if kind == "page":
        page = db.get(Page, object_id)
        if page is None or not page.image_key:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
        data = get_store().get(page.image_key)
        audit(db, viewer, "VIEW_PAGE", claim_id=page.claim_id,
              entity_type="page", entity_id=page.id, ip=client_ip(request))
        db.commit()
        return Response(content=data, media_type="image/png", headers={"Cache-Control": "private, max-age=300"})
    f = db.get(UploadedFile, object_id)
    if f is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
    data = get_store().get(f.storage_key)
    audit(db, viewer, "VIEW_DOCUMENT", claim_id=f.claim_id,
          entity_type="file", entity_id=f.id, ip=client_ip(request))
    db.commit()
    return Response(content=data, media_type=f.content_type,
                    headers={"Content-Disposition": f'inline; filename="{f.original_filename}"', "Cache-Control": "private, max-age=300"})
