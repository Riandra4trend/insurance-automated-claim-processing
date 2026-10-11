"""Confidence calibration from officer decisions (CL-FR-73): every override is a training signal.

Per recommendation status, (raw confidence, officer agreed?) pairs are fitted with isotonic regression (pool
adjacent violators). Until enough decisions exist the raw score is used, shrunk towards the observed agreement
rate as data accumulates.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Decision

MIN_SAMPLES = 30
CACHE_SECONDS = 600


@dataclass
class IsotonicModel:
    x: np.ndarray
    y: np.ndarray
    n: int

    def predict(self, value: float) -> float:
        return float(np.interp(value, self.x, self.y))


def fit_isotonic(raw: list[float], agree: list[bool]) -> IsotonicModel | None:
    if len(raw) < MIN_SAMPLES:
        return None
    order = np.argsort(raw)
    xs = np.asarray(raw, dtype=float)[order]
    ys = np.asarray(agree, dtype=float)[order]
    # pool adjacent violators
    blocks: list[list[float]] = []  # [sum_y, count, mean_x]
    for x, y in zip(xs, ys):
        blocks.append([y, 1.0, x])
        # pool violators and equal neighbours (equal means do not change the fit but give the smoothing real counts)
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] >= blocks[-1][0] / blocks[-1][1]:
            y2, c2, x2 = blocks.pop()
            y1, c1, x1 = blocks.pop()
            blocks.append([y1 + y2, c1 + c2, (x1 * c1 + x2 * c2) / (c1 + c2)])
    bx = np.asarray([b[2] for b in blocks])
    by = np.asarray([b[0] / b[1] for b in blocks])
    # Laplace smoothing keeps calibrated values away from hard 0/1 with few samples
    counts = np.asarray([b[1] for b in blocks])
    by = (by * counts + 0.5) / (counts + 1.0)
    return IsotonicModel(bx, np.clip(by, 0.02, 0.99), len(raw))


class Calibrator:
    def __init__(self) -> None:
        self._models: dict[str, IsotonicModel | None] = {}
        self._loaded_at = 0.0
        self._lock = threading.Lock()

    def _refresh(self, db: Session) -> None:
        rows = db.execute(select(Decision.recommendation_status, Decision.recommendation_raw_confidence, Decision.agrees_with_recommendation)
                          .where(Decision.agrees_with_recommendation.is_not(None), Decision.recommendation_raw_confidence.is_not(None))).all()
        grouped: dict[str, tuple[list[float], list[bool]]] = {}
        for status, raw, agree in rows:
            g = grouped.setdefault(status, ([], []))
            g[0].append(float(raw))
            g[1].append(bool(agree))
        self._models = {status: fit_isotonic(r, a) for status, (r, a) in grouped.items()}
        self._loaded_at = time.time()

    def calibrate(self, db: Session, status: str, raw: float) -> float:
        with self._lock:
            if time.time() - self._loaded_at > CACHE_SECONDS:
                self._refresh(db)
            model = self._models.get(status)
        if model is None:
            return round(raw, 4)
        return round(model.predict(raw), 4)

    def invalidate(self) -> None:
        self._loaded_at = 0.0

    def stats(self) -> dict[str, int]:
        return {k: (m.n if m else 0) for k, m in self._models.items()}


calibrator = Calibrator()
