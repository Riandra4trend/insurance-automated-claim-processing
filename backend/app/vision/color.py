"""Dominant vehicle colour from a photo (k-means in HSV), mapped to STNK colour names."""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image


def _name(h: float, s: float, v: float) -> str | None:
    # OpenCV HSV: H 0..180, S/V 0..255
    if v < 55:
        return "BLACK"
    if s < 45:
        if v > 205:
            return "WHITE"
        if v > 135:
            return "SILVER"
        return "GRAY"
    if h < 9 or h >= 165:
        return "RED" if v > 90 else "BROWN"
    if h < 22:
        return "ORANGE" if v > 150 else "BROWN"
    if h < 35:
        return "YELLOW"
    if h < 85:
        return "GREEN"
    if h < 130:
        return "BLUE"
    return None  # purple / magenta: not a standard STNK colour


def dominant_color(img: Image.Image, bbox: list[float] | None = None) -> tuple[str | None, float]:
    """Return (colour name, share of the largest cluster). bbox is normalised [x0, y0, x1, y1]."""
    rgb = np.asarray(img.convert("RGB"))
    h, w = rgb.shape[:2]
    if bbox:
        x0, y0, x1, y1 = bbox
        # shrink the box to avoid background, wheels and glass at the edges
        dx, dy = (x1 - x0) * 0.18, (y1 - y0) * 0.22
        x0, x1, y0, y1 = x0 + dx, x1 - dx, y0 + dy, y1 - dy
    else:
        x0, y0, x1, y1 = 0.25, 0.3, 0.75, 0.75
    crop = rgb[int(y0 * h) : max(int(y1 * h), int(y0 * h) + 2), int(x0 * w) : max(int(x1 * w), int(x0 * w) + 2)]
    if crop.size == 0:
        return None, 0.0
    crop = cv2.resize(crop, (64, 64), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(crop, cv2.COLOR_RGB2HSV).reshape(-1, 3).astype(np.float32)
    k = 4
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    _, labels, centers = cv2.kmeans(hsv, k, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.flatten(), minlength=k)
    order = np.argsort(-counts)
    for idx in order:
        name = _name(*centers[idx])
        if name:
            return name, float(counts[idx] / counts.sum())
    return None, 0.0
