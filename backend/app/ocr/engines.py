"""OCR engines.

* RapidOcrEngine - PP-OCRv6 detection + recognition exported to ONNX, CPU friendly. Default engine; also used
  for scene text in photos (plates, odometer, chassis number).
* PaddleOcrVlEngine - PaddleOCR-VL-1.6 + PP-DocLayoutV3 behind a serving endpoint (GPU). Best for complex
  layouts and tables; falls back to RapidOCR per page on failure.
"""
from __future__ import annotations

import base64
import html
import io
import logging
import re
import threading
import time
from typing import Any, Protocol

import httpx
import numpy as np
from PIL import Image

from app.config import get_settings
from app.ocr.types import OcrLine, OcrResult, sort_reading_order
from app.vision.imageio import downscale

log = logging.getLogger(__name__)


class OcrEngine(Protocol):
    name: str
    version: str

    def run(self, img: Image.Image) -> OcrResult: ...


class RapidOcrEngine:
    name = "pp-ocrv6"

    def __init__(self) -> None:
        import rapidocr
        from rapidocr import RapidOCR

        logging.getLogger("RapidOCR").setLevel(logging.WARNING)
        self._engine = RapidOCR()
        self._lock = threading.Lock()
        self.version = f"PP-OCRv6 small (rapidocr {getattr(rapidocr, '__version__', '?')}, onnxruntime)"

    def run(self, img: Image.Image, max_side: int = 1600) -> OcrResult:
        work = downscale(img, max_side)
        w, h = work.size
        arr = np.asarray(work.convert("RGB"))[:, :, ::-1].copy()
        with self._lock:
            res = self._engine(arr)
        txts = getattr(res, "txts", None) or ()
        scores = getattr(res, "scores", None) or ()
        boxes = getattr(res, "boxes", None)
        lines: list[OcrLine] = []
        if boxes is not None and len(txts):
            for text, score, box in zip(txts, scores, boxes):
                text = str(text).strip()
                if not text:
                    continue
                pts = np.asarray(box, dtype=float)
                x0, y0 = pts[:, 0].min() / w, pts[:, 1].min() / h
                x1, y1 = pts[:, 0].max() / w, pts[:, 1].max() / h
                lines.append(OcrLine(id="", text=text, conf=float(score), bbox=[max(0, x0), max(0, y0), min(1, x1), min(1, y1)]))
        return OcrResult(engine=self.name, lines=sort_reading_order(lines))


def _html_table_rows(fragment: str) -> list[str]:
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", fragment, flags=re.S | re.I):
        cells = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, flags=re.S | re.I)]
        if any(cells):
            rows.append(" | ".join(cells))
    return rows


def _find_blocks(obj: Any) -> list[dict]:
    """Locate the parsing block list in a PaddleOCR-VL / PaddleX serving response, whatever the nesting."""
    if isinstance(obj, list) and obj and all(isinstance(x, dict) for x in obj) and any("block_content" in x for x in obj):
        return obj
    if isinstance(obj, dict):
        for value in obj.values():
            found = _find_blocks(value)
            if found:
                return found
    if isinstance(obj, list):
        for value in obj:
            found = _find_blocks(value)
            if found:
                return found
    return []


class PaddleOcrVlEngine:
    """Client for a PaddleOCR-VL serving endpoint (PaddleX pipeline serving, `layout-parsing` route)."""

    name = "paddleocr-vl-1.6"

    def __init__(self, url: str, timeout: float = 120.0):
        self.url = url.rstrip("/")
        self.timeout = timeout
        self.version = "PaddleOCR-VL-1.6 + PP-DocLayoutV3"
        self._healthy_until = 0.0

    def healthy(self) -> bool:
        if time.time() < self._healthy_until:
            return True
        try:
            r = httpx.get(self.url + "/health", timeout=5)
            ok = r.status_code < 500
        except httpx.HTTPError:
            ok = False
        if ok:
            self._healthy_until = time.time() + 60
        return ok

    def run(self, img: Image.Image) -> OcrResult:
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "PNG")
        payload = {"file": base64.b64encode(buf.getvalue()).decode(), "fileType": 1}
        r = httpx.post(self.url + "/layout-parsing", json=payload, timeout=self.timeout)
        r.raise_for_status()
        data = r.json()
        blocks = _find_blocks(data)
        w, h = img.size
        lines: list[OcrLine] = []
        md_parts: list[str] = []
        for block in blocks:
            content = str(block.get("block_content") or "").strip()
            bbox = block.get("block_bbox") or block.get("bbox") or [0, 0, w, h]
            if not content:
                continue
            md_parts.append(content)
            label = str(block.get("block_label") or "")
            texts = _html_table_rows(content) if (label == "table" or "<table" in content.lower()) else [
                t.strip() for t in content.splitlines() if t.strip()
            ]
            if not texts:
                continue
            x0, y0, x1, y1 = (float(v) for v in bbox[:4])
            step = (y1 - y0) / len(texts)
            for i, text in enumerate(texts):
                lines.append(OcrLine(id="", text=text, conf=0.95, bbox=[x0 / w, (y0 + i * step) / h, x1 / w, (y0 + (i + 1) * step) / h]))
        return OcrResult(engine=self.name, lines=sort_reading_order(lines), markdown="\n\n".join(md_parts) or None)


class FallbackOcr:
    """Primary engine with per-page fallback (keeps intake working when the GPU service is down)."""

    def __init__(self, primary: OcrEngine | None, fallback: OcrEngine | None):
        self.primary, self.fallback = primary, fallback
        self.name = primary.name if primary else (fallback.name if fallback else "none")
        self.version = " / ".join(e.version for e in (primary, fallback) if e) or "none"

    def run(self, img: Image.Image) -> OcrResult:
        if self.primary is not None:
            try:
                return self.primary.run(img)
            except Exception as exc:  # noqa: BLE001
                log.warning("primary OCR (%s) failed, falling back: %s", self.primary.name, exc)
        if self.fallback is not None:
            return self.fallback.run(img)
        return OcrResult(engine="none")


_lock = threading.Lock()
_doc_ocr: FallbackOcr | None = None
_scene_ocr: OcrEngine | None = None
_rapid: RapidOcrEngine | None = None
_rapid_failed = False


def _get_rapid() -> RapidOcrEngine | None:
    global _rapid, _rapid_failed
    if _rapid is None and not _rapid_failed:
        try:
            _rapid = RapidOcrEngine()
        except Exception as exc:  # noqa: BLE001
            _rapid_failed = True
            log.error("RapidOCR (PP-OCRv6) unavailable: %s", exc)
    return _rapid


def get_document_ocr() -> FallbackOcr:
    global _doc_ocr
    if _doc_ocr is not None:
        return _doc_ocr
    with _lock:
        if _doc_ocr is None:
            s = get_settings()
            primary: OcrEngine | None = None
            if s.ocr_engine in ("auto", "paddleocr_vl") and s.paddleocr_vl_url:
                primary = PaddleOcrVlEngine(s.paddleocr_vl_url)
            fallback = _get_rapid() if s.ocr_engine != "none" else None
            if s.ocr_engine == "rapidocr":
                primary = None
            _doc_ocr = FallbackOcr(primary, fallback)
    return _doc_ocr


def get_scene_ocr() -> OcrEngine | None:
    """Scene text (plates, odometers, chassis stamps): PP-OCRv6."""
    if get_settings().ocr_engine == "none":
        return None
    with _lock:
        return _get_rapid()


def ocr_versions() -> dict[str, str]:
    return {"document_ocr": get_document_ocr().version, "scene_ocr": (get_scene_ocr().version if get_scene_ocr() else "none")}
