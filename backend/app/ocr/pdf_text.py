"""Exact text + coordinates from digital PDFs (no OCR needed)."""
from __future__ import annotations

from collections import defaultdict

import pymupdf

from app.ocr.types import OcrLine, OcrResult, sort_reading_order

MIN_TEXT_CHARS = 20  # fewer characters => treat as a scanned page and OCR the rendered image


def extract_text_layer(page: pymupdf.Page) -> OcrResult | None:
    words = page.get_text("words")
    if not words or sum(len(w[4]) for w in words) < MIN_TEXT_CHARS:
        return None
    rot = page.rotation_matrix  # text coordinates are unrotated; the rendered image is rotated
    view = page.rect  # visible (rotated) page rectangle
    width, height = view.width or 1, view.height or 1
    grouped: dict[tuple[int, int], list] = defaultdict(list)
    for w in words:
        grouped[(w[5], w[6])].append(w)
    lines: list[OcrLine] = []
    for (_block, _line), ws in grouped.items():
        ws.sort(key=lambda w: w[0])
        # split a PDF "line" at large horizontal gaps (label ..... value columns)
        segments: list[list] = [[ws[0]]]
        for prev, cur in zip(ws, ws[1:]):
            gap = cur[0] - prev[2]
            line_h = max(prev[3] - prev[1], 1)
            if gap > 3.0 * line_h:
                segments.append([cur])
            else:
                segments[-1].append(cur)
        for seg in segments:
            r = pymupdf.Rect(min(w[0] for w in seg), min(w[1] for w in seg), max(w[2] for w in seg), max(w[3] for w in seg))
            r = r * rot
            r.normalize()
            text = " ".join(w[4] for w in seg).strip()
            if not text:
                continue
            bbox = [
                max(0.0, min(1.0, (r.x0 - view.x0) / width)),
                max(0.0, min(1.0, (r.y0 - view.y0) / height)),
                max(0.0, min(1.0, (r.x1 - view.x0) / width)),
                max(0.0, min(1.0, (r.y1 - view.y0) / height)),
            ]
            lines.append(OcrLine(id="", text=text, conf=1.0, bbox=bbox))
    return OcrResult(engine="pdf-text-layer", lines=sort_reading_order(lines))
