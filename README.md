# Claim Triage — Insurance Automated Claim Processing (PRD 3)

Motor-vehicle claim triage for an Indonesian insurer. Every uploaded document is read, classified and checked;
photos are assessed for damage; coverage, consistency and fraud signals are evaluated with editable rule tables;
the claims officer receives a recommendation with calibrated confidence, a damage range, net payable and the top
three reasons — each linked to the evidence. **A human makes every final decision.**

```
Policyholder / officer / partner API
        │  upload (PDF, JPG, PNG, HEIC ≤ 50 files) ── instant quality check (blur, glare, dark, cropped, resolution)
        ▼
  durable job queue (DB) ──► worker ──► (optional) Temporal workflow
        │
        ├─ ingest: decrypt, render pages, pHash/dHash, embeddings, EXIF
        ├─ OCR: PDF text layer │ PP-OCRv6 (CPU, ONNX) │ PaddleOCR-VL-1.6 (GPU service)
        ├─ classify pages (keywords + SigLIP 2) → split multi-document PDFs → live checklist
        ├─ policy from core system (cache when it is down)
        ├─ extract fields (rules + LLM behind the privacy gate) → normalise / validate (NIK, plate, VIN, IDR, dates)
        ├─ damage: RF-DETR-Seg parts + damage → severity table → price list × labour → cost range
        ├─ integrity: metadata vs incident, editing traces, reused photos/documents across all claims
        └─ assess: GoRules ZEN tables (coverage, consistency, integrity, red flags, deductible,
                   recommendation, routing) → checks, flags, fraud score, net payable, recommendation,
                   Gemini/Qwen narrative (template fallback), SLA + authority routing
        ▼
  Review workbench (evidence viewer with field / damage overlays) → decision with reason code
  → supervisor / committee sign-off above authority and for every decline → core system + webhooks
```

## Quick start (local, no Docker)

Requirements: Python 3.11+ (tested on 3.14), Node 20+.

```bash
# backend
cd backend
python -m venv .venv
.venv/Scripts/activate            # Windows   (Linux/macOS: source .venv/bin/activate)
pip install -e ".[dev]"
python -m app.demo.load           # optional: 5 demo claims + historical claims (~2 min, OCR runs on CPU)
uvicorn app.main:app --reload --port 8000     # API docs: http://localhost:8000/api/v1/docs

# frontend (second terminal)
cd frontend
npm install
npm run dev                        # http://localhost:5173  (proxies /api to :8000)
```

Port 8000 already taken on your machine? Run the API on another port and point the frontend at it:
`uvicorn app.main:app --reload --port 8010` and `API_PROXY_TARGET=http://localhost:8010 npm run dev`
(PowerShell: `$env:API_PROXY_TARGET="http://localhost:8010"; npm run dev`). For Docker set `API_PORT` / `WEB_PORT`.

The development configuration uses SQLite and a local encrypted object store under `backend/.data`, an embedded
worker, local login and deterministic development encryption keys (never use those with real data).

## Docker

```bash
cp .env.example .env               # adjust; production needs MASTER_KEY, BLIND_INDEX_KEY, JWT_SECRET / Keycloak
docker compose up --build          # postgres+pgvector, seaweedfs (S3), api, 2 workers, frontend
open http://localhost:8080
docker compose exec api python -m app.demo.load          # demo data
# optional profiles: --profile keycloak | temporal | llm | gpu  (see docker-compose.yml)
```

## Demo accounts and scenarios

Password for every demo account: `demo1234` (development only — not seeded in production).

| Account | Role | Notes |
| --- | --- | --- |
| `siti`, `budi`, `dewi.k` | policyholder | own demo claims A, B, D |
| `officer` | claims officer | authority Rp25M (role default) |
| `officer2` | claims officer | personal authority limit Rp15M |
| `supervisor`, `supervisor2` | supervisor | Rp100M; sign off declines (four-eyes) |
| `committee` | committee | above Rp100M |
| `siu` | fraud analyst | SIU queue, cases, link graph, red-flag tables |
| `surveyor` | surveyor | inspection assignments |
| `admin` | claims ops admin | rule tables, checklists, authority limits, pricing, webhooks, imports |

`python -m app.demo.load` creates one claim per recommendation outcome (dates are relative to today):

| Claim | Situation | Recommendation |
| --- | --- | --- |
| A | rear-ended at a traffic light, complete and consistent evidence | **Fast-track approve** (~91%) |
| B | front collision; invoice bills a mirror and a door that photos show undamaged | **Requires review** — "verify invoice lines 7 and 9 with the workshop" (the PRD example card) |
| C | SIM and claim form missing, blurry close-up | **Request more info** (customer prompted, SLA paused) |
| D | 12 days after inception, 7 days after a sum-insured increase, photo reused from an old claim, bank account shared with an unrelated claimant, photo taken before the incident | **Refer to investigation** |
| E | flood after the policy expired, no flood extension | **Likely not covered** (decline needs supervisor sign-off) |

`python -m app.demo.load --export DIR` also writes the scenario files so you can upload them yourself.

## Configuration highlights

All settings are environment variables (see [.env.example](.env.example)).

* **Models are pluggable and optional.** Without GPUs the system runs end-to-end on CPU: PDF text layers +
  PP-OCRv6 (RapidOCR/ONNX), keyword page classification, classic image embeddings, rule-based extraction.
  Plug in PaddleOCR-VL-1.6 (`PADDLEOCR_VL_URL`), SigLIP 2 (`pip install -e .[ml]`), a fine-tuned RF-DETR-Seg
  (`DAMAGE_WEIGHTS_PATH`), the supervised fraud model and an LLM gateway without code changes. Training scripts
  are in [ml/](ml/README.md).
* **Damage model in development:** synthetic demo photos carry ground-truth annotations that a development backend
  reads — only for claims marked `SYNTHETIC`, never in production. Real claims without a trained model are routed to
  manual / surveyor damage assessment (`DAMAGE_MODEL_UNAVAILABLE`).
* **Privacy gate (blocking):** each LLM step declares whether it sees personal data; the Gemini free tier is
  refused for such steps unless the claim is synthetic / de-identified and the environment is not production. The
  API refuses to start in production with an unsafe route.
* **Rules without code:** coverage, consistency, integrity, red flags, severity, deductible, recommendation and
  routing are GoRules ZEN decision tables (JDM), versioned, editable in the admin UI (or the GoRules editor), and
  published only when syntax checks and embedded tests pass.

## Tests

```bash
cd backend
pytest                              # 119 tests: unit, integrations (mocked LLM/core/webhooks), API, end-to-end (~2 min, OCR on CPU)
TEST_DATABASE_URL=postgresql+psycopg://claims:claims@localhost:55432/claims_test pytest   # against PostgreSQL
python ../ml/eval/make_cases.py && python ../ml/eval/run_prompt_evals.py --baseline rules --steps extraction
cd ../frontend && npm run build     # TypeScript check + production build
```

CI (`.github/workflows/ci.yml`) runs the backend suite on SQLite **and** PostgreSQL + pgvector, checks that the
Alembic migrations match the models, builds the frontend and both Docker images.

## PRD traceability

✅ implemented · ◐ partial · ✗ not implemented

| ID | Requirement | Status | Where |
| --- | --- | --- | --- |
| CL-FR-01 | Portal, officer-assisted upload; OD / TL / TPL | ✅ | `frontend` portal + officer intake, `services/claims.py` |
| CL-FR-02 | Checklist per claim type | ✅ | `rules/defaults.py` (CHECKLIST), `services/checklist.py`, admin editor |
| CL-FR-03 | Photo capture guidance | ✅ | `i18n.PHOTO_SLOTS`, portal checklist |
| CL-FR-04 | Instant quality check → retake | ✅ | `vision/quality.py` at upload; readability after OCR |
| CL-FR-05 | PDF/JPG/PNG/HEIC, multi-page, ≤ 50 files | ✅ | `services/uploads.py`, `vision/imageio.py` |
| CL-FR-06 | WhatsApp intake (P1) | ◐ | integration API (`/integration/claims`, channel WHATSAPP); bot not included |
| CL-FR-07 | Health claims (P1) | ◐ | doc types, classification keywords, checklist behind `HEALTH_CLAIMS_ENABLED`; no health extraction schemas yet |
| CL-FR-10 | Page classification | ✅ | `classify/` (keywords + SigLIP 2 head / zero-shot, declared-slot prior) |
| CL-FR-11 | Split multi-document PDFs | ✅ | `classify/splitter.py` |
| CL-FR-12 | Missing documents, live status | ✅ | checklist + INTAKE job + portal polling |
| CL-FR-13 | Duplicates: hash, near-dup pages, reused photos | ✅ | upload SHA-256, `step_duplicates`, `step_integrity` |
| CL-FR-20 | Field extraction per schema | ✅ | `extract/specs.py`, `rule_extractors.py`, LLM extraction |
| CL-FR-21 | Value, confidence, page, bbox; highlight | ✅ | `ExtractedField`, workbench overlay |
| CL-FR-22 | Normalisation; NIK structure + birth date | ✅ | `normalize/` |
| CL-FR-23 | Corrections logged → training data | ✅ | `FieldCorrection`, `/admin/training/corrections` |
| CL-FR-24 | Arithmetic checks | ✅ | `extract/doc_checks.py` (+ amount-in-words on kwitansi) |
| CL-FR-30 | Vehicle + viewpoint | ✅ | `damage/detector.py`, SigLIP zero-shot, slot fallback |
| CL-FR-31 | Part + damage segmentation | ✅ | RF-DETR-Seg adapter; `ml/damage_seg` (needs insurer-trained weights) |
| CL-FR-32 | Severity → repair action | ✅ | `severity` decision table |
| CL-FR-33 | Cost range from price list + labour | ✅ | `damage/costing.py`, price-list gap report |
| CL-FR-34 | Same vehicle across photos; plate vs STNK / policy | ✅ | `damage/consistency.py`, consistency table |
| CL-FR-35 | Narrative vs damage (P1) | ✅ | `narrative_match` |
| CL-FR-36 | Estimate vs photos (P1) | ✅ | `unverified_estimate_lines` |
| CL-FR-37 | Total-loss indicator (P1) | ✅ | configurable threshold (default 75%) |
| CL-FR-38 | Pre-existing damage vs inception survey (P2) | ✗ | — |
| CL-FR-40 | Metadata checks | ✅ | `vision/metadata.py` (ExifTool or Pillow), integrity table |
| CL-FR-41 | Reused-image search | ✅ | pHash + dHash + embeddings (pgvector) across all claims |
| CL-FR-42 | Tampering detection (P1) | ◐ | editing-software traces, arithmetic / amount-in-words mismatches; no pixel forensics |
| CL-FR-43 | AI-generated image detection (P2) | ✗ | — |
| CL-FR-50 | Coverage checks | ✅ | `coverage` + `sim_class` tables |
| CL-FR-51 | Cross-document consistency | ✅ | `consistency` table + facts in `pipeline/assess.py` |
| CL-FR-52 | Deductible, sum insured → net payable | ✅ | `services/payable.py`, `deductible` table |
| CL-FR-53 | Semantic contradiction check (P1) | ✅ | LLM step `contradiction` (when enabled) |
| CL-FR-60 | Red-flag rules | ✅ | `red_flags` table, `services/fraud.py` |
| CL-FR-61 | Peer anomaly score (P1) | ✅ | robust z-score vs same model / make |
| CL-FR-62 | Supervised fraud model + explanations (P1) | ✅ | `ml/fraud/train_lightgbm.py`, `services/fraud_model.py` (SHAP contributions) |
| CL-FR-63 | Link analysis graph (P1) | ✅ | `services/graph.py`, SIU graph view |
| CL-FR-64 | Reason codes; score routes, never declines | ✅ | flags + recommendation table; declines are human-only |
| CL-FR-70 | Recommendation, calibrated confidence, top-3 reasons with evidence | ✅ | `services/recommendation.py`, `services/calibration.py` |
| CL-FR-71 | Narrative ID/EN by LLM from structured findings | ✅ | narrative step (de-identified) + template fallback |
| CL-FR-72 | Routing by authority, risk, workload | ✅ | `services/routing.py`, `routing` table, authority settings |
| CL-FR-73 | Decisions with reason codes; overrides recalibrate | ✅ | `services/decisions.py` |
| CL-FR-74 | Customer message drafts, reviewed before sending (P1) | ✅ | `services/messages.py` |
| CL-FR-75 | Straight-through approval (P2) | ◐ | readiness metric (98% agreement gate); auto-approval intentionally not built (non-goal) |
| CL-FR-80..82 | Workbench, one-click actions, SLA queues | ✅ | `frontend` officer pages, `/queues/*` |
| CL-FR-83 | Surveyor assignment (P1) | ✅ | `services/surveys.py` |
| CL-FR-90 | REST API + webhooks to core system | ✅ | `core_system/client.py`, `services/webhooks.py` |
| CL-FR-91 | Bulk import of historical claims | ✅ | `services/bulk_import.py` |
| CL-FR-92 | Dashboard | ✅ | `services/dashboard.py` |
| CL-FR-93 | Payment / workshop portal (P2) | ✗ | — |

More detail: [docs/architecture.md](docs/architecture.md) · [docs/compliance.md](docs/compliance.md) ·
[docs/operations.md](docs/operations.md) · [ml/README.md](ml/README.md)

## Project layout

```
backend/   FastAPI app (app/), tests/, Dockerfile
frontend/  React + TypeScript web app (portal, workbench, supervisor, SIU, surveyor, admin)
ml/        training & evaluation: page classifier, RF-DETR-Seg damage model, fraud model, prompt evals, benchmark
infra/     postgres init, keycloak realm, litellm routes, seaweedfs credentials
docs/      architecture, compliance, operations
```
