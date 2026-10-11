from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.enums import ACTIVE_FILE_STATUSES
from app.models import Claim, Document, Page, PipelineRun, UploadedFile
from app.storage import get_store


@dataclass
class Ctx:
    db: Session
    claim: Claim
    run: PipelineRun
    settings: Settings
    business: dict[str, Any]
    kind: str
    _images: dict[str, Image.Image] = field(default_factory=dict)

    @property
    def today(self) -> date:
        return datetime.now(ZoneInfo(self.settings.timezone)).date()

    @property
    def state(self) -> dict[str, Any]:
        return self.run.state or {}

    def put_state(self, key: str, value: Any) -> None:
        self.run.state = {**(self.run.state or {}), key: value}  # reassign so the JSON column is flagged dirty

    def active_files(self) -> list[UploadedFile]:
        return list(self.db.scalars(select(UploadedFile).where(UploadedFile.claim_id == self.claim.id,
                                                               UploadedFile.status.in_([s.value for s in ACTIVE_FILE_STATUSES]))
                                    .order_by(UploadedFile.uploaded_at)))

    def active_pages(self) -> list[Page]:
        file_ids = [f.id for f in self.active_files()]
        if not file_ids:
            return []
        return list(self.db.scalars(select(Page).where(Page.file_id.in_(file_ids)).order_by(Page.created_at, Page.page_index)))

    def active_documents(self) -> list[Document]:
        return list(self.db.scalars(select(Document).where(Document.claim_id == self.claim.id, Document.status == "ACTIVE")
                                    .order_by(Document.created_at)))

    def page_image(self, page: Page) -> Image.Image:
        img = self._images.get(page.id)
        if img is None:
            img = Image.open(io.BytesIO(get_store().get(page.image_key))).convert("RGB")
            self._images[page.id] = img
        return img

    def file_bytes(self, f: UploadedFile) -> bytes:
        return get_store().get(f.storage_key)
