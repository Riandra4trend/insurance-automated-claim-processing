"""Evaluate the deployed damage model on the test split and on the business metric that matters:
estimated repair range vs final approved amount (PRD goal: within +-20% for >= 70% of claims).

    python ml/damage_seg/evaluate.py --data ml/data/damage_coco          # mAP on test split (pycocotools)
    python ml/damage_seg/evaluate.py --business                           # range accuracy on decided claims in the DB
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import DATA_DIR, session  # noqa: E402


def map_on_test(data: Path) -> None:
    from PIL import Image
    from pycocotools.coco import COCO
    from pycocotools.cocoeval import COCOeval

    from app.config import get_settings
    from app.damage.detector import RfDetrDamageModel

    s = get_settings()
    model = RfDetrDamageModel(str(s.damage_weights_path), str(s.damage_class_map_path), 0.05)
    gt = COCO(str(data / "test" / "_annotations.coco.json"))
    results = []
    for img_id, info in gt.imgs.items():
        img = Image.open(data / "test" / info["file_name"]).convert("RGB")
        det = model.model.predict(img, threshold=0.05)
        for box, score, cls in zip(det.xyxy, det.confidence, det.class_id):
            results.append({"image_id": img_id, "category_id": int(cls), "bbox": [float(box[0]), float(box[1]), float(box[2] - box[0]), float(box[3] - box[1])],
                            "score": float(score)})
    if not results:
        raise SystemExit("no detections")
    ev = COCOeval(gt, gt.loadRes(results), "bbox")
    ev.evaluate()
    ev.accumulate()
    ev.summarize()


def business_accuracy() -> None:
    from sqlalchemy import select

    from app.models import Claim

    hits = n = 0
    with session() as db:
        for c in db.scalars(select(Claim).where(Claim.status == "APPROVED", Claim.approved_amount.is_not(None), Claim.damage_low.is_not(None))):
            mid = (c.damage_low + c.damage_high) / 2
            n += 1
            hits += abs(mid - c.approved_amount) / max(1, c.approved_amount) <= 0.2
    print(json.dumps({"claims": n, "within_20pct": hits, "accuracy_pct": round(100 * hits / n, 1) if n else None, "goal_pct": 70}))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=DATA_DIR / "damage_coco")
    ap.add_argument("--business", action="store_true")
    args = ap.parse_args()
    business_accuracy() if args.business else map_on_test(args.data)


if __name__ == "__main__":
    main()
