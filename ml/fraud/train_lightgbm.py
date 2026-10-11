"""Supervised fraud model from SIU outcomes (CL-FR-62, P1).

Labels: SIU cases closed as CONFIRMED_FRAUD / CONFIRMED_LEAKAGE = 1, CLEARED = 0 (open cases are excluded).
Historical bulk-imported outcomes FRAUD / PAID can be added with --include-historical. Features are the exact
facts the pipeline computes (app.services.fraud_model.FEATURES), taken from the recommendation snapshot of each
claim, so training and scoring use one definition. Explanations at run time use LightGBM SHAP contributions.

    python ml/fraud/train_lightgbm.py --min-positives 30
Output: backend/models/fraud_lgbm.txt (+ .json metadata). Monthly retraining is the PRD mitigation for drift.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import MODELS_DIR, session  # noqa: E402


def load_dataset(include_historical: bool) -> tuple[np.ndarray, np.ndarray, list[str]]:
    from sqlalchemy import select

    from app.models import Claim, Recommendation, SIUCase
    from app.services.fraud_model import FEATURES, features_from_facts

    names = [p for p, _ in FEATURES]
    X, y = [], []
    with session() as db:
        for case in db.scalars(select(SIUCase).where(SIUCase.closed_at.is_not(None))):
            rec = db.scalar(select(Recommendation).where(Recommendation.claim_id == case.claim_id).order_by(Recommendation.created_at))
            if rec is None or not rec.facts:
                continue
            feats = features_from_facts(rec.facts)
            X.append([feats[n] for n in names])
            y.append(1 if case.status in ("CONFIRMED_FRAUD", "CONFIRMED_LEAKAGE") else 0)
        if include_historical:
            for c in db.scalars(select(Claim).where(Claim.is_historical.is_(True), Claim.historical_outcome.in_(["FRAUD", "PAID"]))):
                meta = c.historical_meta or {}
                if "facts" in meta:
                    feats = features_from_facts(meta["facts"])
                    X.append([feats[n] for n in names])
                    y.append(1 if c.historical_outcome == "FRAUD" else 0)
    return np.asarray(X, dtype=float), np.asarray(y, dtype=int), names


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-positives", type=int, default=30)
    ap.add_argument("--include-historical", action="store_true")
    ap.add_argument("--out", type=Path, default=MODELS_DIR / "fraud_lgbm.txt")
    args = ap.parse_args()

    import lightgbm as lgb
    from sklearn.metrics import average_precision_score, roc_auc_score
    from sklearn.model_selection import StratifiedKFold

    X, y, names = load_dataset(args.include_historical)
    if y.sum() < args.min_positives or (len(y) - y.sum()) < args.min_positives:
        raise SystemExit(f"not enough labelled outcomes yet: {int(y.sum())} positive / {int(len(y) - y.sum())} negative "
                         f"(need >= {args.min_positives} each) - keep using the rule-based red flags")
    params = {"objective": "binary", "learning_rate": 0.05, "num_leaves": 15, "min_data_in_leaf": 20, "feature_fraction": 0.8,
              "bagging_fraction": 0.8, "bagging_freq": 1, "lambda_l2": 1.0, "is_unbalance": True, "verbose": -1}
    aucs, aps = [], []
    for tr, te in StratifiedKFold(n_splits=5, shuffle=True, random_state=7).split(X, y):
        booster = lgb.train(params, lgb.Dataset(X[tr], y[tr], feature_name=names), num_boost_round=300)
        p = booster.predict(X[te])
        aucs.append(roc_auc_score(y[te], p))
        aps.append(average_precision_score(y[te], p))
    print(f"5-fold ROC-AUC {np.mean(aucs):.3f} +- {np.std(aucs):.3f}; PR-AUC {np.mean(aps):.3f} (base rate {y.mean():.3f})")
    booster = lgb.train(params, lgb.Dataset(X, y, feature_name=names), num_boost_round=300)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    booster.save_model(str(args.out))
    importance = sorted(zip(names, booster.feature_importance("gain")), key=lambda kv: -kv[1])[:10]
    meta = {"version": f"fraud-lgbm-{date.today().isoformat()}", "features": names, "n": int(len(y)), "positives": int(y.sum()),
            "cv_roc_auc": float(np.mean(aucs)), "cv_pr_auc": float(np.mean(aps)), "top_features": [k for k, _ in importance]}
    args.out.with_suffix(".json").write_text(json.dumps(meta, indent=2))
    print(f"saved {args.out}; the pipeline picks it up automatically (flag MODEL_FRAUD_SCORE_HIGH at probability >= 0.7, editable in red_flags)")


if __name__ == "__main__":
    main()
