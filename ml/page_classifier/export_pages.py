"""Export labelled page images for the page classifier (CL-FR-10).

A page is considered labelled when its class is trustworthy:
  * an officer reclassified it (class_source == "officer"), or
  * its document has at least one officer-ACCEPTED/CORRECTED field (a human worked on it with that type), or
  * --include-confident: the model was >= 0.95 confident and nobody objected (weak labels, use with care).
Images are decrypted from object storage and written to <out>/<DOC_TYPE>/<page_id>.png.

    python ml/page_classifier/export_pages.py --out ml/data/pages
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import DATA_DIR, session  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DATA_DIR / "pages")
    ap.add_argument("--include-confident", action="store_true")
    ap.add_argument("--exclude-synthetic", action="store_true", help="skip SYNTHETIC claims (recommended for the production model)")
    args = ap.parse_args()

    from sqlalchemy import select

    from app.models import Claim, Document, ExtractedField, Page
    from app.storage import get_store

    store = get_store()
    counts: Counter[str] = Counter()
    with session() as db:
        reviewed_docs = set(db.scalars(select(ExtractedField.document_id).where(ExtractedField.status.in_(["ACCEPTED", "CORRECTED"]))))
        q = select(Page, Claim.data_class).join(Claim, Claim.id == Page.claim_id).where(Page.page_class.is_not(None), Page.image_key.is_not(None))
        for page, data_class in db.execute(q):
            if args.exclude_synthetic and data_class == "SYNTHETIC":
                continue
            trusted = page.class_source == "officer" or (page.document_id in reviewed_docs)
            if not trusted and not (args.include_confident and (page.class_confidence or 0) >= 0.95):
                continue
            if page.document_id:
                doc = db.get(Document, page.document_id)
                if doc is not None and doc.status != "ACTIVE":
                    continue
            target = args.out / page.page_class
            target.mkdir(parents=True, exist_ok=True)
            (target / f"{page.id}.png").write_bytes(store.get(page.image_key))
            counts[page.page_class] += 1
    print("exported:", dict(counts))
    print("NOTE: exported images contain personal data - keep them inside the secured training environment.")


if __name__ == "__main__":
    main()
