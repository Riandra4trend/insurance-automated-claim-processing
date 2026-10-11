"""Vehicle / viewpoint / damage detection backends.

* RfDetrDamageModel - RF-DETR-Seg fine-tuned on the insurer's historical claim photos (ml/damage_seg). Class map
  file assigns each class id to a "part", "damage" or "vehicle" class.
* DemoAnnotationModel - development only: reads ground-truth annotations that the synthetic data generator embeds
  in the photo. It runs ONLY for claims marked SYNTHETIC and never in production (it would be trivially spoofable).
* No model -> photos are still fingerprinted, OCR'd for plates and checked for metadata; damage assessment is
  routed to an officer / surveyor (DAMAGE_MODEL_UNAVAILABLE).
"""
from __future__ import annotations

import io
import json
import logging
import threading
from dataclasses import dataclass, field
from typing import Any, Protocol

import cv2
import numpy as np
from PIL import Image

from app.config import get_settings
from app.damage.taxonomy import PARTS
from app.enums import DataClass

log = logging.getLogger(__name__)
DEMO_KEY = "claims-demo"


@dataclass
class Detection:
    part: str
    damage_type: str
    confidence: float
    bbox: list[float]
    polygon: list[list[float]] | None = None
    area_ratio: float | None = None


@dataclass
class PhotoAnalysis:
    model: str
    version: str
    source: str  # MODEL | DEMO
    vehicle_detected: bool | None = None
    vehicle_bbox: list[float] | None = None
    viewpoint: str | None = None
    viewpoint_confidence: float | None = None
    detections: list[Detection] = field(default_factory=list)
    visible_parts: list[str] = field(default_factory=list)


class DamageModel(Protocol):
    name: str
    version: str
    source: str

    def analyze(self, data: bytes, img: Image.Image) -> PhotoAnalysis | None: ...


def read_demo_annotation(data: bytes) -> dict[str, Any] | None:
    try:
        img = Image.open(io.BytesIO(data))
        raw = img.info.get(DEMO_KEY) or img.info.get("comment")
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", "ignore")
        if not raw:
            return None
        payload = json.loads(raw)
        return payload.get(DEMO_KEY, payload) if isinstance(payload, dict) else None
    except Exception:  # noqa: BLE001
        return None


class DemoAnnotationModel:
    name = "demo-annotations"
    version = "synthetic-ground-truth-v1"
    source = "DEMO"

    def analyze(self, data: bytes, img: Image.Image) -> PhotoAnalysis | None:
        ann = read_demo_annotation(data)
        if not ann:
            return None
        dets = []
        for d in ann.get("damages", []):
            if d.get("part") not in PARTS:
                continue
            dets.append(Detection(part=d["part"], damage_type=d["damage_type"], confidence=float(d.get("confidence", 0.9)),
                                  bbox=list(d["bbox"]), polygon=d.get("polygon"), area_ratio=d.get("area_ratio")))
        return PhotoAnalysis(model=self.name, version=self.version, source=self.source,
                             vehicle_detected=ann.get("vehicle_detected", True), vehicle_bbox=ann.get("vehicle_bbox"),
                             viewpoint=ann.get("viewpoint"), viewpoint_confidence=float(ann.get("viewpoint_confidence", 0.9)),
                             detections=dets, visible_parts=list(ann.get("visible_parts", [])))


def _mask_polygon(mask: np.ndarray) -> list[list[float]] | None:
    h, w = mask.shape[:2]
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    c = max(contours, key=cv2.contourArea)
    c = cv2.approxPolyDP(c, 0.01 * cv2.arcLength(c, True), True)
    return [[round(float(p[0][0]) / w, 4), round(float(p[0][1]) / h, 4)] for p in c]


def viewpoint_from_parts(parts: list[str]) -> tuple[str | None, float]:
    zones = {PARTS[p]["zone"] for p in parts if p in PARTS}
    front, rear, left, right = "FRONT" in zones, "REAR" in zones, "LEFT" in zones, "RIGHT" in zones
    if len(parts) <= 1:
        return ("CLOSE_UP", 0.6) if parts else (None, 0.0)
    for cond, vp in ((front and left, "FRONT_LEFT"), (front and right, "FRONT_RIGHT"), (rear and left, "REAR_LEFT"),
                     (rear and right, "REAR_RIGHT"), (front, "FRONT"), (rear, "REAR"), (left, "LEFT"), (right, "RIGHT")):
        if cond:
            return vp, 0.75
    return None, 0.0


class RfDetrDamageModel:
    source = "MODEL"

    def __init__(self, weights: str, class_map_path: str, min_conf: float):
        import rfdetr

        cls = None
        for name in ("RFDETRSegPreview", "RFDETRSeg", "RFDETRSegMedium", "RFDETRSegSmall"):
            cls = getattr(rfdetr, name, None)
            if cls is not None:
                break
        if cls is None:
            raise RuntimeError("installed rfdetr has no segmentation model class")
        self.model = cls(pretrain_weights=weights)
        with open(class_map_path, encoding="utf-8") as fh:
            raw = json.load(fh)
        self.class_map = {int(k): v for k, v in raw.items()}
        self.min_conf = min_conf
        self.name = "rf-detr-seg"
        self.version = f"rf-detr-seg:{weights.rsplit('/', 1)[-1]}"
        self._lock = threading.Lock()

    def analyze(self, data: bytes, img: Image.Image) -> PhotoAnalysis | None:
        with self._lock:
            det = self.model.predict(img, threshold=self.min_conf)
        w, h = img.size
        masks = getattr(det, "mask", None)
        parts: list[tuple[str, np.ndarray | None, float, np.ndarray]] = []
        damages: list[tuple[str, np.ndarray | None, float, np.ndarray]] = []
        vehicle_boxes = []
        for i in range(len(det.xyxy)):
            info = self.class_map.get(int(det.class_id[i]))
            if not info:
                continue
            mask = masks[i] if masks is not None else None
            entry = (info["name"], mask, float(det.confidence[i]), det.xyxy[i])
            if info["kind"] == "part":
                parts.append(entry)
            elif info["kind"] == "damage":
                damages.append(entry)
            elif info["kind"] == "vehicle":
                vehicle_boxes.append(det.xyxy[i])
        detections: list[Detection] = []
        for dtype, dmask, conf, box in damages:
            best_part, best_overlap, part_area = None, 0.0, None
            for pname, pmask, _pc, pbox in parts:
                if dmask is not None and pmask is not None:
                    overlap = float((dmask & pmask).sum()) / max(1.0, float(dmask.sum()))
                    area = float(pmask.sum())
                else:  # box overlap fallback
                    ix = max(0.0, min(box[2], pbox[2]) - max(box[0], pbox[0]))
                    iy = max(0.0, min(box[3], pbox[3]) - max(box[1], pbox[1]))
                    overlap = ix * iy / max(1.0, (box[2] - box[0]) * (box[3] - box[1]))
                    area = float((pbox[2] - pbox[0]) * (pbox[3] - pbox[1]))
                if overlap > best_overlap:
                    best_part, best_overlap, part_area = pname, overlap, area
            if best_part is None or best_overlap < 0.2:
                continue
            damage_area = float(dmask.sum()) if dmask is not None else float((box[2] - box[0]) * (box[3] - box[1]))
            detections.append(Detection(
                part=best_part, damage_type=dtype, confidence=conf,
                bbox=[float(box[0]) / w, float(box[1]) / h, float(box[2]) / w, float(box[3]) / h],
                polygon=_mask_polygon(dmask) if dmask is not None else None,
                area_ratio=round(min(1.0, damage_area / max(1.0, part_area or 1.0)), 4),
            ))
        visible = sorted({p[0] for p in parts})
        vp, vp_conf = viewpoint_from_parts(visible)
        vbox = None
        if vehicle_boxes:
            b = max(vehicle_boxes, key=lambda x: (x[2] - x[0]) * (x[3] - x[1]))
            vbox = [float(b[0]) / w, float(b[1]) / h, float(b[2]) / w, float(b[3]) / h]
        elif parts:
            vbox = [min(float(p[3][0]) for p in parts) / w, min(float(p[3][1]) for p in parts) / h,
                    max(float(p[3][2]) for p in parts) / w, max(float(p[3][3]) for p in parts) / h]
        return PhotoAnalysis(model=self.name, version=self.version, source=self.source,
                             vehicle_detected=bool(parts or vehicle_boxes), vehicle_bbox=vbox, viewpoint=vp,
                             viewpoint_confidence=vp_conf, detections=detections, visible_parts=visible)


_lock = threading.Lock()
_rfdetr: RfDetrDamageModel | None = None
_rfdetr_failed = False
_demo = DemoAnnotationModel()


def _load_rfdetr() -> RfDetrDamageModel | None:
    global _rfdetr, _rfdetr_failed
    s = get_settings()
    with _lock:
        if _rfdetr is None and not _rfdetr_failed:
            if not s.damage_weights_path.exists() or not s.damage_class_map_path.exists():
                _rfdetr_failed = True
                return None
            try:
                _rfdetr = RfDetrDamageModel(str(s.damage_weights_path), str(s.damage_class_map_path), s.damage_min_confidence)
                log.info("RF-DETR-Seg damage model loaded: %s", _rfdetr.version)
            except Exception as exc:  # noqa: BLE001
                _rfdetr_failed = True
                log.error("RF-DETR-Seg damage model failed to load: %s", exc)
    return _rfdetr


def get_damage_model(data_class: str) -> DamageModel | None:
    s = get_settings()
    if s.damage_backend in ("rfdetr", "auto"):
        model = _load_rfdetr()
        if model is not None:
            return model
    demo_allowed = not s.is_production and data_class == DataClass.SYNTHETIC
    if s.damage_backend in ("demo", "auto") and demo_allowed:
        return _demo
    return None
