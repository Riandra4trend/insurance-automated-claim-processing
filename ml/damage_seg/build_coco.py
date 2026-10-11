"""Build a COCO instance-segmentation dataset for RF-DETR-Seg (CL-FR-31).

Two kinds of classes are learned jointly: vehicle PARTS (bumper, door, lamp ...) and DAMAGE types (dent, scratch,
crack, shattered glass, broken lamp, tear). At inference the damage mask is assigned to the part it overlaps most,
which yields part + damage type + area ratio (severity rules). The class map written here is read by
app.damage.detector.RfDetrDamageModel.

Sources (combine as available):
  --labelled-coco DIR   exports from the labelling tool (CVAT / Label Studio COCO) with images; category names
                        must be part codes (FRONT_BUMPER ...) or damage codes (DENT ...)
  --from-db             officer / surveyor damage findings on non-synthetic claims (bbox, optional polygon) -
                        boxes without polygons should be pre-labelled with SAM first (prelabel_sam.py)

    python ml/damage_seg/build_coco.py --labelled-coco ml/data/labelled --from-db --out ml/data/damage_coco
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import DATA_DIR, MODELS_DIR, session  # noqa: E402

DAMAGE_CLASSES = ["DENT", "SCRATCH", "CRACK", "SHATTERED_GLASS", "BROKEN_LAMP", "TEAR"]


def categories() -> tuple[list[dict], dict[str, int], dict[str, dict]]:
    from app.damage.taxonomy import PARTS

    names = [p for p in PARTS if not PARTS[p].get("hidden")] + DAMAGE_CLASSES
    cats = [{"id": i, "name": n, "supercategory": "damage" if n in DAMAGE_CLASSES else "part"} for i, n in enumerate(names)]
    class_map = {str(i): {"kind": "damage" if n in DAMAGE_CLASSES else "part", "name": n} for i, n in enumerate(names)}
    return cats, {n: i for i, n in enumerate(names)}, class_map


def from_labelled(src: Path, name_to_id: dict[str, int]) -> list[tuple[Path, dict, list[dict]]]:
    items = []
    for ann_file in src.rglob("*.json"):
        coco = json.loads(ann_file.read_text(encoding="utf-8"))
        cat_names = {c["id"]: c["name"].upper().replace(" ", "_") for c in coco.get("categories", [])}
        by_image: dict[int, list[dict]] = {}
        for a in coco.get("annotations", []):
            name = cat_names.get(a["category_id"])
            if name in name_to_id:
                by_image.setdefault(a["image_id"], []).append({**a, "category_id": name_to_id[name]})
        for img in coco.get("images", []):
            path = ann_file.parent / img["file_name"]
            if path.exists() and img["id"] in by_image:
                items.append((path, img, by_image[img["id"]]))
    return items


def from_db(tmp: Path, name_to_id: dict[str, int]) -> list[tuple[Path, dict, list[dict]]]:
    from sqlalchemy import select

    from app.models import Claim, DamageFinding, Page
    from app.storage import get_store

    store = get_store()
    items = []
    tmp.mkdir(parents=True, exist_ok=True)
    with session() as db:
        rows = db.execute(select(DamageFinding, Page).join(Page, Page.id == DamageFinding.page_id).join(Claim, Claim.id == Page.claim_id)
                          .where(DamageFinding.status == "ACTIVE", DamageFinding.source.in_(["OFFICER", "SURVEYOR"]), Claim.data_class != "SYNTHETIC")).all()
        grouped: dict[str, tuple[Page, list]] = {}
        for finding, page in rows:
            grouped.setdefault(page.id, (page, []))[1].append(finding)
        for page_id, (page, findings) in grouped.items():
            path = tmp / f"{page_id}.png"
            path.write_bytes(store.get(page.image_key))
            w, h = page.width, page.height
            anns = []
            for f in findings:
                if not f.bbox:
                    continue
                x0, y0, x1, y1 = f.bbox
                box = [x0 * w, y0 * h, (x1 - x0) * w, (y1 - y0) * h]
                poly = [[c for pt in (f.polygon or [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]) for c in (pt[0] * w, pt[1] * h)]]
                anns.append({"category_id": name_to_id[f.damage_type], "bbox": box, "segmentation": poly, "area": box[2] * box[3], "iscrowd": 0})
            if anns:
                items.append((path, {"file_name": path.name, "width": w, "height": h}, anns))
    return items


def write_split(items, out: Path, cats: list[dict]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    images, annotations = [], []
    ann_id = 1
    for img_id, (path, img, anns) in enumerate(items, start=1):
        target = out / f"{img_id:06d}{path.suffix}"
        shutil.copy(path, target)
        images.append({"id": img_id, "file_name": target.name, "width": img["width"], "height": img["height"]})
        for a in anns:
            annotations.append({"id": ann_id, "image_id": img_id, "category_id": a["category_id"], "bbox": a["bbox"],
                                "segmentation": a.get("segmentation") or [], "area": a.get("area") or a["bbox"][2] * a["bbox"][3], "iscrowd": 0})
            ann_id += 1
    (out / "_annotations.coco.json").write_text(json.dumps({"images": images, "annotations": annotations, "categories": cats}))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--labelled-coco", type=Path, default=None)
    ap.add_argument("--from-db", action="store_true")
    ap.add_argument("--out", type=Path, default=DATA_DIR / "damage_coco")
    ap.add_argument("--valid", type=float, default=0.15)
    ap.add_argument("--test", type=float, default=0.1)
    args = ap.parse_args()
    cats, name_to_id, class_map = categories()
    items = []
    if args.labelled_coco:
        items += from_labelled(args.labelled_coco, name_to_id)
    if args.from_db:
        items += from_db(args.out / "_tmp_db", name_to_id)
    if not items:
        raise SystemExit("no labelled images found")
    random.Random(7).shuffle(items)
    n = len(items)
    n_test, n_valid = int(n * args.test), int(n * args.valid)
    write_split(items[:n_test], args.out / "test", cats)
    write_split(items[n_test:n_test + n_valid], args.out / "valid", cats)
    write_split(items[n_test + n_valid:], args.out / "train", cats)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    (MODELS_DIR / "damage_classes.json").write_text(json.dumps(class_map, indent=2))
    print(f"{n} images -> {args.out} (train/valid/test); class map -> {MODELS_DIR / 'damage_classes.json'}")


if __name__ == "__main__":
    main()
