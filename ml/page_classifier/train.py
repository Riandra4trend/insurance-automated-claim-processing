"""Train the page-classification head: SigLIP 2 image embeddings + multinomial logistic regression (CL-FR-10).

Output: backend/models/page_classifier_head.npz with W [C, D], b [C], classes [C] - loaded by
app.classify.classifier._Head. Fast, self-hosted, no personal data leaves the environment.

    python ml/page_classifier/train.py --data ml/data/pages --model google/siglip2-base-patch16-224
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import DATA_DIR, MODELS_DIR  # noqa: E402


def embed_all(paths: list[Path], model_id: str, batch: int = 32) -> np.ndarray:
    import torch
    from PIL import Image
    from transformers import AutoModel, AutoProcessor

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = AutoModel.from_pretrained(model_id).to(device).eval()
    proc = AutoProcessor.from_pretrained(model_id)
    out = []
    with torch.no_grad():
        for i in range(0, len(paths), batch):
            imgs = [Image.open(p).convert("RGB") for p in paths[i:i + batch]]
            feats = model.get_image_features(**proc(images=imgs, return_tensors="pt").to(device))
            feats = feats / feats.norm(dim=-1, keepdim=True)
            out.append(feats.float().cpu().numpy())
            print(f"embedded {min(i + batch, len(paths))}/{len(paths)}", end="\r")
    print()
    return np.concatenate(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=DATA_DIR / "pages")
    ap.add_argument("--model", default="google/siglip2-base-patch16-224")
    ap.add_argument("--out", type=Path, default=MODELS_DIR / "page_classifier_head.npz")
    ap.add_argument("--min-per-class", type=int, default=10)
    ap.add_argument("--C", type=float, default=4.0)
    args = ap.parse_args()

    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import classification_report, confusion_matrix
    from sklearn.model_selection import train_test_split

    classes = sorted(d.name for d in args.data.iterdir() if d.is_dir() and len(list(d.glob("*.png"))) >= args.min_per_class)
    if len(classes) < 2:
        raise SystemExit(f"need at least 2 classes with >= {args.min_per_class} pages in {args.data}")
    paths, labels = [], []
    for idx, cls in enumerate(classes):
        for p in sorted((args.data / cls).glob("*.png")):
            paths.append(p)
            labels.append(idx)
    y = np.asarray(labels)
    X = embed_all(paths, args.model)
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, stratify=y, random_state=7)
    clf = LogisticRegression(C=args.C, max_iter=3000, class_weight="balanced")
    clf.fit(X_tr, y_tr)
    pred = clf.predict(X_te)
    print(classification_report(y_te, pred, target_names=classes, digits=3))
    print("confusion matrix (rows = truth):\n", confusion_matrix(y_te, pred))
    clf.fit(X, y)  # final model on all data
    args.out.parent.mkdir(parents=True, exist_ok=True)
    np.savez(args.out, W=clf.coef_.astype(np.float32), b=clf.intercept_.astype(np.float32), classes=np.asarray(classes))
    (args.out.with_suffix(".json")).write_text(json.dumps({"model": args.model, "classes": classes, "n": int(len(y))}, indent=2))
    print(f"saved {args.out}  - set CLASSIFIER_BACKEND=siglip (or auto) and SIGLIP_MODEL_ID={args.model}")


if __name__ == "__main__":
    main()
