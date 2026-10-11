"""Pre-label damage masks from boxes with a Segment Anything model to speed up labelling (PRD: SAM 3 pre-labeling).

Input: a COCO file whose annotations have boxes but no (or rectangular) segmentation. Output: the same file with
polygon masks predicted from the box prompts, for a labeller to correct in CVAT / Label Studio.
The default checkpoint is SAM via `transformers`; point --model at a SAM 3 checkpoint once its licence terms have
been reviewed (the PRD flags "check terms").

    python ml/damage_seg/prelabel_sam.py --coco ml/data/damage_coco/train/_annotations.coco.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np


def mask_to_polygon(mask: np.ndarray) -> list[float]:
    import cv2

    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return []
    c = max(contours, key=cv2.contourArea)
    c = cv2.approxPolyDP(c, 0.004 * cv2.arcLength(c, True), True)
    return [float(v) for pt in c for v in pt[0]]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--coco", type=Path, required=True)
    ap.add_argument("--model", default="facebook/sam-vit-base")
    ap.add_argument("--only-rectangles", action="store_true", default=True, help="re-label only boxes without a real polygon")
    args = ap.parse_args()

    import torch
    from PIL import Image
    from transformers import SamModel, SamProcessor

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = SamModel.from_pretrained(args.model).to(device).eval()
    proc = SamProcessor.from_pretrained(args.model)
    coco = json.loads(args.coco.read_text(encoding="utf-8"))
    images = {i["id"]: i for i in coco["images"]}
    by_image: dict[int, list[dict]] = {}
    for a in coco["annotations"]:
        seg = a.get("segmentation") or []
        if args.only_rectangles and seg and len(seg[0]) > 8:
            continue
        by_image.setdefault(a["image_id"], []).append(a)
    done = 0
    for image_id, anns in by_image.items():
        img = Image.open(args.coco.parent / images[image_id]["file_name"]).convert("RGB")
        boxes = [[[a["bbox"][0], a["bbox"][1], a["bbox"][0] + a["bbox"][2], a["bbox"][1] + a["bbox"][3]] for a in anns]]
        inputs = proc(img, input_boxes=boxes, return_tensors="pt").to(device)
        with torch.no_grad():
            out = model(**inputs, multimask_output=False)
        masks = proc.image_processor.post_process_masks(out.pred_masks.cpu(), inputs["original_sizes"].cpu(), inputs["reshaped_input_sizes"].cpu())[0]
        for a, m in zip(anns, masks):
            poly = mask_to_polygon(m[0].numpy())
            if len(poly) >= 6:
                a["segmentation"] = [poly]
                a["area"] = float(m[0].sum())
                a["prelabel"] = args.model
                done += 1
    args.coco.write_text(json.dumps(coco))
    print(f"pre-labelled {done} masks - review them in the labelling tool before training")


if __name__ == "__main__":
    main()
