"""Supervised fraud model (CL-FR-62, P1): LightGBM trained on SIU outcomes, with per-claim explanations.

The feature definition below is shared by training (ml/fraud/) and scoring so they can never drift apart.
Explanations use LightGBM's native SHAP contributions (pred_contrib=True); no extra dependency at runtime.
The model only adds a flag with a weight - like every flag it can route to investigation but never declines.
"""
from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any

from app.config import get_settings

log = logging.getLogger(__name__)

# (dotted fact path, value used when the fact is unknown)
FEATURES: list[tuple[str, float]] = [
    ("policy.days_since_inception", -1), ("policy.days_to_end", -1), ("policy.days_since_si_increase", -1),
    ("policy.is_renewal", 0), ("history.claims_12m", 0), ("notification.calendar_days", -1),
    ("shared.bank_unrelated", 0), ("shared.phone_unrelated", 0), ("integrity.photo_days_before_incident", 0),
    ("integrity.photo_days_after_incident", 0), ("integrity.reused_photo_count", 0), ("integrity.editing_software_count", 0),
    ("integrity.gps_max_km", -1), ("integrity.duplicate_claim_docs_other_claims", 0), ("damage.high", -1),
    ("damage.share_of_value", -1), ("damage.findings", 0), ("anomaly.score", -1), ("links.linked_claims", 0),
    ("names.ktp_policy", -1), ("extraction.min_key_confidence", -1), ("extraction.nik_invalid", 0),
    ("amounts.invoice_estimate_ratio", -1), ("completeness.missing_nonblocking", 0),
]


def _lookup(facts: dict[str, Any], path: str) -> Any:
    cur: Any = facts
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def features_from_facts(facts: dict[str, Any]) -> dict[str, float]:
    out: dict[str, float] = {}
    for path, default in FEATURES:
        value = _lookup(facts, path)
        if isinstance(value, bool):
            value = float(value)
        out[path] = float(value) if isinstance(value, (int, float)) else float(default)
    return out


class FraudModel:
    def __init__(self, model_path: Path):
        import lightgbm as lgb

        self.booster = lgb.Booster(model_file=str(model_path))
        meta_path = model_path.with_suffix(".json")
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        self.features = meta.get("features") or [p for p, _ in FEATURES]
        self.version = meta.get("version", model_path.name)
        self._lock = threading.Lock()

    def score(self, facts: dict[str, Any]) -> dict[str, Any]:
        feats = features_from_facts(facts)
        row = [[feats.get(name, -1.0) for name in self.features]]
        with self._lock:
            prob = float(self.booster.predict(row)[0])
            contrib = self.booster.predict(row, pred_contrib=True)[0]  # SHAP values + bias as last element
        ranked = sorted(zip(self.features, contrib[:-1]), key=lambda kv: abs(kv[1]), reverse=True)[:3]
        return {"probability": round(prob, 4), "version": self.version,
                "top_features": [{"feature": name, "contribution": round(float(c), 4), "value": feats.get(name)} for name, c in ranked]}


_model: FraudModel | None = None
_loaded = False
_lock = threading.Lock()


def get_fraud_model() -> FraudModel | None:
    global _model, _loaded
    if _loaded:
        return _model
    with _lock:
        if not _loaded:
            path = get_settings().fraud_model_path
            if path.exists():
                try:
                    _model = FraudModel(path)
                    log.info("supervised fraud model loaded: %s", _model.version)
                except Exception as exc:  # noqa: BLE001 - lightgbm missing or bad file: rules still work
                    log.warning("fraud model not loaded (%s)", exc)
            _loaded = True
    return _model
