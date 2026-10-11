"""Instant capture-quality check (CL-FR-04): blur, glare, darkness, over-exposure, cropping, resolution.

Runs in ~50-150 ms on CPU so it can answer the upload request directly. "fail" issues ask the customer to
retake; "warn" issues are shown but do not block. Readability (OCR confidence) is assessed later in the
pipeline because it needs OCR.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import cv2
import numpy as np
from PIL import Image

from app.vision.imageio import downscale

THRESHOLDS = {
    "document": {"blur_fail": 35.0, "blur_warn": 80.0, "glare_fail": 0.05, "glare_warn": 0.015},
    "photo": {"blur_fail": 20.0, "blur_warn": 45.0, "glare_fail": 0.25, "glare_warn": 0.12},
}


@dataclass
class QualityIssue:
    code: str
    severity: str  # fail | warn
    value: float
    threshold: float


@dataclass
class QualityReport:
    issues: list[QualityIssue] = field(default_factory=list)
    metrics: dict[str, float] = field(default_factory=dict)
    kind: str = "unknown"

    @property
    def needs_retake(self) -> bool:
        return any(i.severity == "fail" for i in self.issues)

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "needs_retake": self.needs_retake,
            "issues": [asdict(i) for i in self.issues],
            "metrics": {k: round(float(v), 4) for k, v in self.metrics.items()},
        }


def _sharpness(gray: np.ndarray) -> float:
    """75th percentile of Laplacian variance over textured tiles (flat car panels / sky don't count)."""
    lap = cv2.Laplacian(gray, cv2.CV_64F)
    h, w = gray.shape
    ty, tx = max(1, h // 6), max(1, w // 6)
    variances = []
    for y in range(0, h - ty + 1, ty):
        for x in range(0, w - tx + 1, tx):
            tile = gray[y : y + ty, x : x + tx]
            if tile.std() > 12:
                variances.append(lap[y : y + ty, x : x + tx].var())
    if not variances:
        return float(lap.var())
    return float(np.percentile(variances, 75))


def _glare_ratio(rgb: np.ndarray, gray: np.ndarray) -> float:
    """Specular glare: mid-sized clipped, unsaturated highlights sitting ON a bright surface (paper, paint).

    Excluded: the whole frame being white (over-exposure / blank page), a large white region that *is* the
    document (> 25% of the frame), and white objects against a dark background (a card on a table)."""
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    mask = ((hsv[:, :, 2] >= 250) & (hsv[:, :, 1] <= 30)).astype(np.uint8)
    if mask.mean() > 0.6:
        return 0.0
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    total = gray.size
    glare = 0
    kernel = np.ones((15, 15), np.uint8)
    for i in range(1, n):
        area = stats[i, cv2.CC_STAT_AREA]
        if area < total * 0.003 or area > total * 0.25:
            continue
        comp = (labels == i).astype(np.uint8)
        ring = cv2.dilate(comp, kernel) & (1 - comp)
        if not ring.any():
            continue
        ring_mean = float(gray[ring.astype(bool)].mean())
        if 140 <= ring_mean < 235:
            glare += area
    return glare / total


def _cropped_sides(gray: np.ndarray) -> tuple[int, float]:
    """Text / edges running into the frame border suggest the document is cut off."""
    edges = cv2.Canny(gray, 60, 160)
    h, w = edges.shape
    b = max(4, int(0.025 * min(h, w)))
    center = edges[b:-b, b:-b].mean() / 255 if h > 2 * b and w > 2 * b else 0
    strips = [edges[:b, :], edges[-b:, :], edges[:, :b], edges[:, -b:]]
    densities = [s.mean() / 255 for s in strips]
    sides = sum(1 for d in densities if d > 0.08 and d > 0.75 * max(center, 1e-6))
    return sides, max(densities)


def assess_quality(img: Image.Image, kind: str = "unknown") -> QualityReport:
    """kind: 'document' (camera photo / scan of a document), 'photo' (vehicle or scene) or 'unknown'."""
    report = QualityReport(kind=kind)
    th = THRESHOLDS["document" if kind == "document" else "photo"]
    w, h = img.size
    report.metrics.update(width=w, height=h)

    short = min(w, h)
    if short < 480:
        report.issues.append(QualityIssue("QUALITY_LOW_RESOLUTION", "fail", short, 480))
    elif short < 720:
        report.issues.append(QualityIssue("QUALITY_LOW_RESOLUTION", "warn", short, 720))

    small = downscale(img, 1024)
    rgb = np.asarray(small)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

    # Brightness on the HSV value channel: a red or black car panel is dark in luminance but well exposed.
    value = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)[:, :, 2]
    mean = float(value.mean())
    p99 = float(np.percentile(value, 99))
    std = float(gray.std())
    report.metrics.update(brightness=mean, brightness_p99=p99, contrast=std)
    if mean < 25 or p99 < 110:
        report.issues.append(QualityIssue("QUALITY_TOO_DARK", "fail", mean, 25))
    elif mean < 55:
        report.issues.append(QualityIssue("QUALITY_TOO_DARK", "warn", mean, 55))
    if mean > 240 and std < 18:
        report.issues.append(QualityIssue("QUALITY_OVEREXPOSED", "fail", mean, 240))

    sharp = _sharpness(gray)
    report.metrics["sharpness"] = sharp
    if std >= 4:  # (near-)blank pages have no texture to judge
        if sharp < th["blur_fail"]:
            report.issues.append(QualityIssue("QUALITY_BLURRY", "fail", sharp, th["blur_fail"]))
        elif sharp < th["blur_warn"]:
            report.issues.append(QualityIssue("QUALITY_BLURRY", "warn", sharp, th["blur_warn"]))

    glare = _glare_ratio(rgb, gray)
    report.metrics["glare_ratio"] = glare
    if glare > th["glare_fail"]:
        report.issues.append(QualityIssue("QUALITY_GLARE", "fail", glare, th["glare_fail"]))
    elif glare > th["glare_warn"]:
        report.issues.append(QualityIssue("QUALITY_GLARE", "warn", glare, th["glare_warn"]))

    if kind == "document":
        sides, density = _cropped_sides(gray)
        report.metrics["border_edge_density"] = density
        if sides >= 1:
            report.issues.append(QualityIssue("QUALITY_CROPPED", "warn", sides, 1))
    return report


def readability_issue(ocr_confidence: float | None, line_count: int, is_document: bool) -> QualityIssue | None:
    """Post-OCR check: a document page we cannot read must be retaken."""
    if not is_document:
        return None
    if line_count < 3:
        return QualityIssue("QUALITY_UNREADABLE", "fail", float(line_count), 3)
    if ocr_confidence is not None and ocr_confidence < 0.6:
        return QualityIssue("QUALITY_UNREADABLE", "fail", ocr_confidence, 0.6)
    return None
