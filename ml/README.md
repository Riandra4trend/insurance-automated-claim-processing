# ML: training, evaluation, benchmark

All scripts import the backend package (`ml/common.py` puts `backend/` on the path) and use the same configuration
(`DATABASE_URL`, `DATA_DIR`, keys). Exported data contains personal data — run inside the secured environment.

```bash
pip install -e "../backend[ml,fraud]" && pip install -r requirements.txt   # GPU recommended
```

## Page classifier (CL-FR-10) — SigLIP 2 + logistic head

```bash
python ml/page_classifier/export_pages.py --out ml/data/pages --exclude-synthetic   # officer-confirmed labels
python ml/page_classifier/train.py --data ml/data/pages                            # -> backend/models/page_classifier_head.npz
```
At run time the head is combined with keyword evidence; without it SigLIP runs zero-shot (if installed) or
keywords alone.

## Damage segmentation (CL-FR-31) — RF-DETR-Seg

```bash
python ml/damage_seg/build_coco.py --labelled-coco ml/data/labelled --from-db --out ml/data/damage_coco
python ml/damage_seg/prelabel_sam.py --coco ml/data/damage_coco/train/_annotations.coco.json   # box -> mask pre-labels
python ml/damage_seg/train_rfdetr.py --data ml/data/damage_coco --epochs 60
python ml/damage_seg/evaluate.py --data ml/data/damage_coco      # mAP on the test split
python ml/damage_seg/evaluate.py --business                      # range vs approved amount (goal: ±20% for ≥70%)
```
Classes are vehicle parts plus damage types; at inference each damage mask is assigned to the part it overlaps most
(area ratio feeds the editable `severity` table). Plan from the PRD: label 300 claims / 3,000 photos in weeks 1–4;
public damage datasets only for bootstrapping after a licence check; SAM 3 only after its terms are reviewed.

## Fraud model (CL-FR-62)

```bash
python ml/fraud/train_lightgbm.py --min-positives 30
```
Trains on closed SIU cases using exactly the pipeline facts (`app/services/fraud_model.FEATURES`). The pipeline
loads `backend/models/fraud_lgbm.txt` automatically and raises `MODEL_FRAUD_SCORE_HIGH` (probability ≥ 0.7 —
editable in the `red_flags` table) with the top-3 SHAP contributions as evidence. Retrain monthly.

## LLM prompt evaluation (50 cases per prompt)

```bash
python ml/eval/make_cases.py                                    # synthetic cases (no personal data)
python ml/eval/run_prompt_evals.py --baseline rules --steps extraction   # deterministic baseline
LLM_ENABLED=true python ml/eval/run_prompt_evals.py             # current LLM_ROUTES; exit 1 below threshold
```
Thresholds: extraction field accuracy ≥ 0.95 (PRD key-field target), contradiction F1 ≥ 0.80, narrative and
message checks ≥ 0.95. Run before changing a model ID or prompt version. Baseline on the synthetic set:
163/163 key fields correct with PP-OCRv6 OCR and the rule extractors.

## Throughput benchmark (PRD week 4)

```bash
DATA_DIR=.bench python ml/benchmark/throughput.py --claims 20 --workers 4
```
Reports latency p50/p95 for ~20-page claims and extrapolated claims/day (targets: ≤ 300 s p95, 2,000 claims/day).
