"""File intake (CL-FR-04, CL-FR-05): sniff type, enforce limits, instant quality check, encrypted storage.

Uploads never depend on AI services: the original is stored and processing is queued, so intake keeps working
when OCR / models / LLM are down (NFR availability).
"""
from __future__ import annotations

import io
import logging
import re
from typing import Any

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import new_id
from app.enums import ACTIVE_FILE_STATUSES, PHOTO_DOC_TYPES, UPLOADABLE_STATUSES, DocType, FileStatus, PhotoSlot, Role
from app.i18n import PHOTO_SLOTS, code_text, doc_label
from app.models import Claim, Document, Page, UploadedFile
from app.security.auth import Principal
from app.services.audit import audit
from app.services.claims import active_file_count, ensure_access
from app.services.errors import Conflict, Invalid, NotFound, TooLarge, Unsupported
from app.storage import get_store
from app.vision.hashing import sha256_bytes
from app.vision.imageio import CONTENT_TYPES, HEIF_SUPPORTED, UnsupportedFile, open_image, pdf_info, sniff_kind
from app.vision.metadata import extract_metadata
from app.vision.quality import assess_quality

log = logging.getLogger(__name__)
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._ ()-]+")


def _safe_filename(name: str | None) -> str:
    name = (name or "upload").replace("\\", "/").rsplit("/", 1)[-1]
    name = _SAFE_NAME.sub("_", name).strip(" .") or "upload"
    return name[:200]


def quality_messages(issues: list[dict[str, Any]], item_label: dict[str, str]) -> list[dict[str, Any]]:
    out = []
    for issue in issues:
        text = code_text(issue["code"], {"item": item_label, "value": int(issue["value"]) if issue["code"] == "QUALITY_LOW_RESOLUTION" else issue["value"]})
        out.append({**issue, **text})
    return out


def _item_label(declared_type: str | None, declared_slot: str | None) -> dict[str, str]:
    if declared_slot and declared_slot in PHOTO_SLOTS:
        return PHOTO_SLOTS[declared_slot][0]
    if declared_type:
        return {"id": doc_label(declared_type, "id"), "en": doc_label(declared_type, "en")}
    return {"id": "berkas", "en": "the file"}


def accept_upload(
    db: Session,
    principal: Principal,
    claim: Claim,
    filename: str | None,
    data: bytes,
    declared_type: str | None = None,
    declared_slot: str | None = None,
    replaces_file_id: str | None = None,
) -> dict[str, Any]:
    s = get_settings()
    ensure_access(principal, claim, write=True)
    if claim.status not in UPLOADABLE_STATUSES:
        raise Conflict("UPLOAD_NOT_ALLOWED", "Documents can no longer be added to this claim", "Dokumen tidak dapat ditambahkan lagi ke klaim ini")
    if principal.has(Role.POLICYHOLDER) and not principal.is_staff and claim.status not in (
        "DRAFT", "SUBMITTED", "PROCESSING", "AWAITING_DOCUMENTS", "INFO_REQUESTED", "TRIAGED", "IN_REVIEW", "REFERRED_TO_SIU",
    ):
        raise Conflict("UPLOAD_NOT_ALLOWED", "Documents can no longer be added to this claim")
    if declared_type is not None and declared_type not in {d.value for d in DocType}:
        raise Invalid("INVALID_DOC_TYPE", f"Unknown document type {declared_type}")
    if declared_slot is not None:
        if declared_slot not in {p.value for p in PhotoSlot}:
            raise Invalid("INVALID_SLOT", f"Unknown photo slot {declared_slot}")
        declared_type = declared_type or (DocType.SCENE_PHOTO.value if declared_slot == "SCENE" else DocType.DAMAGE_PHOTO.value)

    replaced: UploadedFile | None = None
    if replaces_file_id:
        replaced = db.get(UploadedFile, replaces_file_id)
        if replaced is None or replaced.claim_id != claim.id or replaced.status not in {x.value for x in ACTIVE_FILE_STATUSES}:
            raise NotFound("FILE_NOT_FOUND", "The file to replace was not found", "Berkas yang akan diganti tidak ditemukan")
        declared_type = declared_type or replaced.declared_type
        declared_slot = declared_slot or replaced.declared_slot

    if not data:
        raise Invalid("EMPTY_FILE", "The file is empty", "Berkas kosong")
    if len(data) > s.max_file_mb * 1024 * 1024:
        raise TooLarge("FILE_TOO_LARGE", f"Files must be at most {s.max_file_mb} MB", f"Ukuran berkas maksimal {s.max_file_mb} MB")
    if replaced is None and active_file_count(db, claim.id) >= s.max_files_per_claim:
        raise Conflict("TOO_MANY_FILES", f"A claim can have at most {s.max_files_per_claim} files", f"Maksimal {s.max_files_per_claim} berkas per klaim")
    kind = sniff_kind(data)
    if kind is None:
        raise Unsupported("UNSUPPORTED_TYPE", "Only PDF, JPG, PNG and HEIC files are accepted", "Hanya berkas PDF, JPG, PNG, dan HEIC yang diterima")
    if kind == "heic" and not HEIF_SUPPORTED:
        raise Unsupported("HEIC_UNAVAILABLE", "HEIC images are not supported on this server; please upload JPG")
    sha = sha256_bytes(data)
    duplicate = db.scalar(select(UploadedFile).where(UploadedFile.claim_id == claim.id, UploadedFile.sha256 == sha,
                                                     UploadedFile.status.in_([x.value for x in ACTIVE_FILE_STATUSES])))
    if duplicate is not None:
        return {"file": duplicate, "duplicate": True, "duplicate_message": code_text("DUP_FILE_SAME_CLAIM", {"item": _item_label(declared_type, declared_slot)})}

    quality: dict[str, Any] = {}
    exif: dict[str, Any] = {}
    page_count = 1
    try:
        if kind == "pdf":
            info = pdf_info(data)
            page_count = info.page_count
            if page_count > s.max_pdf_pages:
                raise TooLarge("PDF_TOO_MANY_PAGES", f"PDFs may have at most {s.max_pdf_pages} pages", f"PDF maksimal {s.max_pdf_pages} halaman")
        else:
            img = open_image(data)
            is_photo = declared_type in {t.value for t in PHOTO_DOC_TYPES} or declared_slot is not None
            quality = assess_quality(img, "photo" if is_photo else ("document" if declared_type else "unknown")).to_dict()
            exif = extract_metadata(data, Image.open(io.BytesIO(data)), kind)
    except UnsupportedFile as exc:
        raise Unsupported(exc.code, str(exc)) from exc

    file_id = new_id()
    ext = {"jpeg": "jpg", "png": "png", "heic": "heic", "pdf": "pdf"}[kind]
    key = f"claims/{claim.id}/files/{file_id}/original.{ext}"
    get_store().put(key, data, CONTENT_TYPES[kind])
    record = UploadedFile(
        id=file_id, claim_id=claim.id, original_filename=_safe_filename(filename), content_type=CONTENT_TYPES[kind], kind=kind,
        size_bytes=len(data), sha256=sha, storage_key=key, page_count=page_count, declared_type=declared_type,
        declared_slot=declared_slot, status=FileStatus.RECEIVED, quality=quality, needs_retake=bool(quality.get("needs_retake")),
        exif=exif, uploaded_by_user_id=principal.user_id if principal.user_id != "integration" else None,
    )
    db.add(record)
    if replaced is not None:
        supersede_file(db, replaced, record.id)
    db.flush()
    audit(db, principal, "FILE_UPLOADED", claim_id=claim.id, entity_type="file", entity_id=file_id,
          details={"kind": kind, "size": len(data), "declared_type": declared_type, "declared_slot": declared_slot,
                   "needs_retake": record.needs_retake, "replaces": replaces_file_id})
    label = _item_label(declared_type, declared_slot)
    return {"file": record, "duplicate": False, "quality_issues": quality_messages(quality.get("issues", []), label)}


def supersede_file(db: Session, old: UploadedFile, new_id_: str | None, status: str = FileStatus.SUPERSEDED) -> None:
    old.status = status
    old.superseded_by_file_id = new_id_
    for doc in db.scalars(select(Document).where(Document.file_id == old.id)):
        doc.status = "INACTIVE"
    for page in db.scalars(select(Page).where(Page.file_id == old.id)):
        page.document_id = None


def delete_file(db: Session, principal: Principal, claim: Claim, file_id: str) -> None:
    ensure_access(principal, claim, write=True)
    f = db.get(UploadedFile, file_id)
    if f is None or f.claim_id != claim.id or f.status in (FileStatus.DELETED, FileStatus.SUPERSEDED):
        raise NotFound("FILE_NOT_FOUND", "File not found", "Berkas tidak ditemukan")
    if not principal.is_staff and claim.status not in ("DRAFT", "AWAITING_DOCUMENTS", "INFO_REQUESTED"):
        raise Conflict("FILE_LOCKED", "Submitted evidence can only be removed by a claims officer", "Bukti yang sudah diajukan hanya dapat dihapus petugas")
    supersede_file(db, f, None, FileStatus.DELETED)  # evidence is retained (soft delete) for audit
    audit(db, principal, "FILE_DELETED", claim_id=claim.id, entity_type="file", entity_id=f.id)


def dismiss_retake(db: Session, principal: Principal, claim: Claim, file_id: str, note: str | None) -> UploadedFile:
    f = db.get(UploadedFile, file_id)
    if f is None or f.claim_id != claim.id:
        raise NotFound("FILE_NOT_FOUND", "File not found")
    f.retake_dismissed = True
    audit(db, principal, "RETAKE_DISMISSED", claim_id=claim.id, entity_type="file", entity_id=f.id, details={"note": note})
    return f
