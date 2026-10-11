"""Fine-tune RF-DETR-Seg on the insurer's damage dataset (CL-FR-31).

Public damage datasets may be used only for bootstrapping, after a licence check (PRD). The dataset directory
must contain train/ valid/ test/ with _annotations.coco.json (see build_coco.py).

    python ml/damage_seg/train_rfdetr.py --data ml/data/damage_coco --epochs 60 --batch 8
Then set DAMAGE_WEIGHTS_PATH / DAMAGE_CLASS_MAP_PATH (defaults: backend/models/...) and DAMAGE_BACKEND=rfdetr.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import DATA_DIR, MODELS_DIR  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=DATA_DIR / "damage_coco")
    ap.add_argument("--out", type=Path, default=Path("ml/runs/rfdetr_seg"))
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--grad-accum", type=int, default=2)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--resolution", type=int, default=576)
    args = ap.parse_args()

    import rfdetr

    cls = next((getattr(rfdetr, n) for n in ("RFDETRSegPreview", "RFDETRSeg", "RFDETRSegMedium") if hasattr(rfdetr, n)), None)
    if cls is None:
        raise SystemExit("this rfdetr version has no segmentation model; pip install -U rfdetr")
    model = cls()  # starts from COCO-pretrained segmentation weights
    model.train(dataset_dir=str(args.data), epochs=args.epochs, batch_size=args.batch, grad_accum_steps=args.grad_accum,
                lr=args.lr, output_dir=str(args.out), resolution=args.resolution, early_stopping=True)
    best = next((p for p in (args.out / "checkpoint_best_total.pth", args.out / "checkpoint_best_ema.pth", args.out / "checkpoint_best_regular.pth")
                 if p.exists()), None)
    if best is None:
        raise SystemExit(f"training finished but no best checkpoint found in {args.out}")
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy(best, MODELS_DIR / "damage_rfdetr_seg.pth")
    print(f"copied {best} -> {MODELS_DIR / 'damage_rfdetr_seg.pth'}; class map: {MODELS_DIR / 'damage_classes.json'}")
    print("evaluate with: python ml/damage_seg/evaluate.py --data", args.data)


if __name__ == "__main__":
    main()
