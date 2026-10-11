"""Page classifier: photo vs document, then document type.

Signals, strongest first: SigLIP 2 trained head (if deployed) > keyword evidence from OCR > SigLIP zero-shot >
the type the customer declared by uploading into a checklist slot. A strong disagreement with the declared type
is reported back to the customer ("this looks like an STNK, not a KTP").
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from app.classify.keywords import keyword_probabilities
from app.config import get_settings
from app.enums import PHOTO_DOC_TYPES, DocType
from app.ocr.types import OcrResult
from app.vision.embedding import get_siglip

log = logging.getLogger(__name__)

DOC_PROMPTS = {
    DocType.KTP: "a photo of an Indonesian national identity card (KTP)",
    DocType.SIM: "a photo of an Indonesian driving licence card (SIM)",
    DocType.STNK: "a photo of an Indonesian vehicle registration certificate (STNK)",
    DocType.POLICY_SCHEDULE: "an insurance policy schedule document",
    DocType.CLAIM_FORM: "a filled insurance claim form",
    DocType.POLICE_REPORT: "an Indonesian police report letter",
    DocType.REPAIR_ESTIMATE: "a car repair cost estimate from a workshop",
    DocType.INVOICE: "an invoice from a car workshop",
    DocType.KWITANSI: "a payment receipt (kwitansi)",
    DocType.BANK_BOOK: "a bank savings book page",
    DocType.DAMAGE_PHOTO: "a photo of a damaged car",
    DocType.SCENE_PHOTO: "a photo of a road accident scene",
    DocType.OTHER: "a document",
}


@dataclass
class PageClass:
    doc_type: str
    confidence: float
    is_photo: bool
    source: str
    scores: dict[str, float] = field(default_factory=dict)
    declared_mismatch: bool = False


def colorfulness(img: Image.Image) -> float:
    """Hasler & Süsstrunk colourfulness: photos score high, documents low."""
    arr = np.asarray(img.convert("RGB").resize((256, 256)), dtype=np.float32)
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    rg, yb = r - g, 0.5 * (r + g) - b
    return float(np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2))


def looks_like_photo(img: Image.Image, ocr: OcrResult | None, has_text_layer: bool) -> bool:
    if has_text_layer:
        return False
    lines = [l for l in (ocr.lines if ocr else []) if l.conf >= 0.5 and len(l.text.strip()) >= 2]
    text_area = sum((l.bbox[2] - l.bbox[0]) * (l.bbox[3] - l.bbox[1]) for l in lines)
    if len(lines) >= 8 or text_area > 0.08:
        return False
    if len(lines) <= 3:
        return True
    return colorfulness(img) > 25


class _Head:
    """Logistic-regression head over SigLIP 2 embeddings (trained by ml/page_classifier/train.py)."""

    def __init__(self, path: Path):
        data = np.load(path, allow_pickle=False)
        self.W, self.b = data["W"], data["b"]
        self.classes = [str(c) for c in data["classes"]]

    def predict(self, emb: np.ndarray) -> dict[str, float]:
        logits = self.W @ emb + self.b
        logits = logits - logits.max()
        p = np.exp(logits)
        p /= p.sum()
        return {c: float(v) for c, v in zip(self.classes, p)}


_head: _Head | None = None
_head_loaded = False
_lock = threading.Lock()


def _get_head() -> _Head | None:
    global _head, _head_loaded
    if _head_loaded:
        return _head
    with _lock:
        if not _head_loaded:
            path = get_settings().page_classifier_head_path
            if path.exists():
                try:
                    _head = _Head(path)
                    log.info("page classifier head loaded (%d classes)", len(_head.classes))
                except Exception as exc:  # noqa: BLE001
                    log.warning("could not load classifier head %s: %s", path, exc)
            _head_loaded = True
    return _head


def classify_page(
    img: Image.Image,
    ocr: OcrResult | None,
    has_text_layer: bool,
    declared_type: str | None = None,
    declared_slot: str | None = None,
) -> PageClass:
    s = get_settings()
    text = ocr.text if ocr else ""
    siglip = get_siglip() if s.classifier_backend in ("auto", "siglip") else None
    photo = looks_like_photo(img, ocr, has_text_layer)
    declared_photo = declared_type in {t.value for t in PHOTO_DOC_TYPES}
    if photo or (declared_photo and not has_text_layer and len(ocr.lines if ocr else []) < 8):
        if declared_slot == "SCENE" or declared_type == DocType.SCENE_PHOTO:
            kind, conf = DocType.SCENE_PHOTO.value, 0.8
        else:
            kind, conf = DocType.DAMAGE_PHOTO.value, 0.8 if declared_photo else 0.65
        source = "heuristic"
        if siglip is not None:
            try:
                probs = siglip.zero_shot(img, [DOC_PROMPTS[DocType.DAMAGE_PHOTO], DOC_PROMPTS[DocType.SCENE_PHOTO]])
                if declared_slot not in ("SCENE",) and probs[1] > 0.75:
                    kind, conf = DocType.SCENE_PHOTO.value, float(probs[1])
                else:
                    conf = max(conf, float(probs[0]) if kind == DocType.DAMAGE_PHOTO else float(probs[1]))
                source = "siglip-zero-shot"
            except Exception as exc:  # noqa: BLE001
                log.debug("siglip zero-shot failed: %s", exc)
        mismatch = bool(declared_type) and not declared_photo
        return PageClass(kind, conf, True, source, {kind: conf}, mismatch)

    probs = keyword_probabilities(text, include_health=s.health_claims_enabled)
    source = "keywords"
    if siglip is not None:
        try:
            head = _get_head()
            if head is not None:
                model_probs = head.predict(siglip.image_features(img))
                source = "siglip-head+keywords"
            else:
                types = [t for t in DOC_PROMPTS if t not in PHOTO_DOC_TYPES]
                zs = siglip.zero_shot(img, [DOC_PROMPTS[t] for t in types])
                model_probs = {str(t): float(p) for t, p in zip(types, zs)}
                source = "siglip-zero-shot+keywords"
            keys = set(probs) | set(model_probs)
            weight_model = 0.6 if head is not None else 0.35
            probs = {k: (1 - weight_model) * probs.get(k, 0.0) + weight_model * model_probs.get(k, 0.0) for k in keys}
        except Exception as exc:  # noqa: BLE001
            log.debug("siglip classification failed: %s", exc)

    best = max(probs, key=probs.get)
    conf = probs[best]
    mismatch = False
    if declared_type and not declared_photo:
        if best == declared_type:
            conf = max(conf, 0.9)
        elif conf < 0.6:
            best, conf, source = declared_type, 0.6, "declared"
        elif conf >= 0.8:
            mismatch = True
    elif declared_type and declared_photo:
        mismatch = True  # a document uploaded into a photo slot
    return PageClass(best, round(float(conf), 4), False, source, {k: round(float(v), 4) for k, v in probs.items() if v >= 0.01}, mismatch)


def viewpoint_from_slot(slot: str | None) -> str | None:
    return {
        "FRONT_LEFT": "FRONT_LEFT", "FRONT_RIGHT": "FRONT_RIGHT", "REAR_LEFT": "REAR_LEFT", "REAR_RIGHT": "REAR_RIGHT",
        "DAMAGE_CLOSEUP": "CLOSE_UP", "PLATE": "CLOSE_UP", "CHASSIS": "CLOSE_UP", "ODOMETER": "INTERIOR",
    }.get(slot or "")


VIEWPOINT_PROMPTS = {
    "FRONT": "a photo of the front of a car", "REAR": "a photo of the rear of a car",
    "LEFT": "a photo of the left side of a car", "RIGHT": "a photo of the right side of a car",
    "FRONT_LEFT": "a photo of a car from the front left corner", "FRONT_RIGHT": "a photo of a car from the front right corner",
    "REAR_LEFT": "a photo of a car from the rear left corner", "REAR_RIGHT": "a photo of a car from the rear right corner",
    "CLOSE_UP": "a close-up photo of a car body panel", "INTERIOR": "a photo of a car dashboard",
}


def viewpoint_zero_shot(img: Image.Image) -> tuple[str, float] | None:
    siglip = get_siglip()
    if siglip is None:
        return None
    try:
        names = list(VIEWPOINT_PROMPTS)
        probs = siglip.zero_shot(img, [VIEWPOINT_PROMPTS[n] for n in names])
        i = int(np.argmax(probs))
        return names[i], float(probs[i])
    except Exception:  # noqa: BLE001
        return None
