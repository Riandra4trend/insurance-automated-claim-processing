"""Split a multi-document upload into logical documents (CL-FR-11).

Rules: consecutive pages of the same multi-page type form one document unless a "page 1 of N" marker restarts
it; card-type documents are one per page except a declared front/back pair; photos are one per page; an
unclassifiable page sandwiched inside a multi-page document is treated as a continuation page.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.enums import CARD_DOC_TYPES, MULTI_PAGE_DOC_TYPES, PHOTO_DOC_TYPES, DocType

_PAGE_MARKER = re.compile(r"(?:HALAMAN|HAL\.?|PAGE)\s*(\d{1,3})\s*(?:DARI|OF|/)\s*(\d{1,3})", re.IGNORECASE)


@dataclass
class PageRef:
    page_id: str
    file_id: str
    page_index: int
    doc_type: str
    confidence: float
    text: str = ""
    declared_type: str | None = None


_DOC_NUMBER = re.compile(
    r"\b(?:NO\.?|NOMOR|NUMBER)\s*(?:INVOICE|ESTIMASI|FAKTUR|POLIS|LAPORAN|KLAIM|POLICY)?\s*[:.]\s*([A-Z0-9][A-Z0-9/\-.]{3,})",
    re.IGNORECASE,
)


def doc_number(text: str) -> str | None:
    """Printed document number (invoice / estimate / policy / report no.) - a change means a new document."""
    m = _DOC_NUMBER.search(text or "")
    return m.group(1).upper().rstrip(".") if m else None


def page_marker(text: str) -> tuple[int, int] | None:
    m = _PAGE_MARKER.search(text or "")
    if not m:
        return None
    cur, total = int(m.group(1)), int(m.group(2))
    return (cur, total) if 1 <= cur <= total else None


def split_file(pages: list[PageRef]) -> list[list[PageRef]]:
    pages = sorted(pages, key=lambda p: p.page_index)
    multi = {t.value for t in MULTI_PAGE_DOC_TYPES}
    cards = {t.value for t in CARD_DOC_TYPES}
    photos = {t.value for t in PHOTO_DOC_TYPES}

    # absorb OTHER pages sandwiched between two pages of the same multi-page document
    for i in range(1, len(pages) - 1):
        prev_t, next_t = pages[i - 1].doc_type, pages[i + 1].doc_type
        if pages[i].doc_type == DocType.OTHER and prev_t == next_t and prev_t in multi:
            pages[i].doc_type = prev_t

    docs: list[list[PageRef]] = []
    for page in pages:
        current = docs[-1] if docs else None
        if current is None or page.doc_type in photos or page.doc_type == DocType.OTHER:
            docs.append([page])
            continue
        head = current[0]
        same_type = head.doc_type == page.doc_type
        if page.doc_type in multi and same_type:
            marker = page_marker(page.text)
            number, first_number = doc_number(page.text), doc_number(head.text)
            if (marker and marker[0] == 1) or (number and first_number and number != first_number):
                docs.append([page])  # "page 1 of N" restart or a different document number
            else:
                current.append(page)
            continue
        if page.doc_type in cards and same_type and len(current) == 1 and page.declared_type == page.doc_type == head.declared_type:
            current.append(page)  # declared front/back of the same card
            continue
        docs.append([page])
    return docs


def split_pages(pages: list[PageRef]) -> list[list[PageRef]]:
    """Split per file (documents never span files)."""
    by_file: dict[str, list[PageRef]] = {}
    for p in pages:
        by_file.setdefault(p.file_id, []).append(p)
    out: list[list[PageRef]] = []
    for file_pages in by_file.values():
        out.extend(split_file(file_pages))
    return out
