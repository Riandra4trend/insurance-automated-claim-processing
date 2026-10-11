# Architecture

## Components

| Component | Technology | Responsibility |
| --- | --- | --- |
| API | FastAPI (`backend/app/main.py`) | intake, review workbench, decisions, admin, integration, signed media |
| Worker | `python -m app.pipeline.worker` | executes queued jobs: INTAKE, TRIAGE, WEBHOOK, CORE_PUSH; SLA monitor; lease recovery |
| Orchestration (optional) | Temporal (`app/pipeline/temporal_app.py`) | one workflow per run with retries/timeouts; the DB queue stays the intake buffer |
| Database | PostgreSQL 16 + pgvector (SQLite for development) | claims, documents, fields, checks, flags, recommendations, decisions, audit, versioned configuration |
| Object storage | SeaweedFS S3 (local folder in development) | originals and rendered pages, envelope-encrypted per object |
| Identity | Keycloak (OIDC, roles) or local JWT | roles: policyholder, officer, supervisor, committee, siu, surveyor, admin, integration |
| Rules | GoRules ZEN (`zen-engine`) | decision tables (JDM) evaluated in-process, versioned in `config_versions` |
| LLM gateway | LiteLLM → Gemini paid tier / vLLM Qwen3.5 | extraction, contradiction check, narrative, message drafts — behind the privacy gate |
| Vision / OCR | PP-OCRv6 (RapidOCR, ONNX), PaddleOCR-VL-1.6 service, SigLIP 2, RF-DETR-Seg | see "AI pipeline" |

## Claim lifecycle

```
DRAFT ─submit─► SUBMITTED ─► PROCESSING ─► TRIAGED ─open─► IN_REVIEW ─decide─┬─ APPROVE ≤ authority ─► APPROVED
   ▲                              │                                         ├─ APPROVE > authority ─► PENDING_APPROVAL ─► APPROVED / back
   │ uploads (INTAKE job:         └─► AWAITING_DOCUMENTS (missing / retake)  ├─ DECLINE ─► PENDING_APPROVAL (supervisor) ─► DECLINED / back
   │ live checklist)                       ▲  new upload → TRIAGE            ├─ REQUEST_INFO ─► INFO_REQUESTED ─ upload ─► PROCESSING …
   │                                       └──────────────────────────────── ├─ REFER ─► REFERRED_TO_SIU ─ SIU outcome ─► IN_REVIEW
                                                                             └─ ESCALATE ─► PENDING_APPROVAL ─► IN_REVIEW
WITHDRAWN (customer, any time before sign-off)
```

`services/claim_state.set_status` is the single place where status changes; it pauses the SLA clock while the
claim waits for the customer and resumes it (shifting the due time) afterwards.

## AI pipeline

Each step runs in its own transaction and records what it did (`Page.steps_done`, document extraction status,
`PipelineRun.steps`), so a retried job resumes instead of repeating work. Officer input is never overwritten:
reviewed fields, reclassified pages and officer / surveyor damage findings survive re-runs.

| Step | What happens | Fallbacks |
| --- | --- | --- |
| ingest | decrypt, sniff type, render PDF pages (≤ 2000 px), EXIF-correct photos, pHash/dHash, embedding, upload quality kept | a corrupt file is marked FAILED; the rest of the claim continues |
| ocr_classify | PDF text layer or OCR; page class from keywords (+ SigLIP 2 head / zero-shot) with the declared checklist slot as prior; KTP religion / marital status / occupation redacted before storage; readability check | OCR outage → classification from the declared type, OCR retried on next run |
| split | consecutive same-type pages → one document; "page 1 of N" restarts; front/back cards; sandwiched continuation pages | — |
| duplicates | near-identical pages / photos inside the claim (pHash + dHash) | low-entropy pages excluded |
| checklist | live completeness for customer and officer | — |
| policy | core system fetch (HTTP) or local mock | core down → cached policy + `COV_POLICY_FROM_CACHE` |
| extract | rule extractors always; LLM when allowed; reconcile (agreement boosts confidence, disagreement → NEEDS_REVIEW) | LLM invalid twice → document routed to a human |
| damage | RF-DETR-Seg parts + damage masks → part, type, area ratio → `severity` table; viewpoint; plate / VIN OCR; dominant colour | no model → manual / surveyor assessment |
| integrity | capture time vs incident, GPS vs scene, editing software, reused photos (pHash → dHash → embedding confirmation, pgvector) and reused claim documents across all claims | missing metadata noted, never flagged on its own |
| assess | document checks, damage costing, facts → `sim_class`, `coverage`, `consistency`, `integrity`, `red_flags`, `deductible`, `recommendation`, `routing` tables → fraud score (noisy-OR of flag weights), net payable, confidence (calibrated), reasons, next step, narrative | LLM down → template narrative |
| notify | webhooks, customer message draft when waiting for documents | delivery retried with backoff |

### Facts and rules

`pipeline/assess.build_facts` turns evidence into plain facts (e.g. `policy.days_from_start`,
`vehicle_ids.chassis_stnk_policy = "NEAR"`, `integrity.reused_photo_count`). The decision tables hold every threshold
and outcome. Each check produced by a table carries the rule key and version plus the evidence (document, page,
bounding box, field) that produced the underlying fact. The recommendation stores the full facts snapshot together
with model and rule versions, so any recommendation can be reproduced.

Recommendation precedence (first matching row of the `recommendation` table): hard coverage failure → likely not
covered; critical integrity flag or fraud score ≥ 60 → refer to investigation; unknown policy / missing required
documents / retakes → request more info; failed checks, low damage confidence, warnings, low-confidence key fields,
elevated risk or amount above the fast-track limit (Rp10M) → requires review; otherwise fast-track approve.

### Confidence

Raw confidence combines key-field extraction confidence, damage confidence, completeness and the number of
warnings / failures (status-specific formulas in `services/recommendation.raw_confidence`). Officer decisions are
the training signal: per recommendation status, (raw confidence, officer agreed) pairs are fitted with isotonic
regression once 30 decisions exist (`services/calibration.py`); the calibrated value is shown.

## Data model

Core entities follow the PRD: Claim, Policy (cache of the core system), Party, Vehicle, UploadedFile, Document, Page,
ExtractedField (+ FieldCorrection), DamageFinding, Check, Flag, Recommendation, Decision, AuditEvent. Operational
tables: ConfigVersion (rules, checklists, settings), PriceListItem / LaborRate / LaborNorm / PriceListGap, Job,
PipelineRun, WebhookSubscription / WebhookDelivery, SIUCase, MessageDraft, SurveyAssignment, Counter.

Personal data (NIK, phone, e-mail, address, bank account, OCR text, extracted values) is AES-256-GCM encrypted at
field level; NIK, phone, bank account and address carry HMAC blind indexes so "same bank account across unrelated
claimants" works without decryption. Files are envelope-encrypted (per-object data key, bound to the object key).

## Security

* Authentication: Keycloak OIDC (RS256 via JWKS, audience `claims-api`, users provisioned on first login) or local
  JWT; partner / core-system calls with `X-API-Key`.
* Authorisation: role checks per endpoint; policyholders only see their own claims (others return 404); integration
  clients only their own channel; authority limits per role with personal limits; four-eyes for sign-off.
* Images and files are served through short-lived HMAC-signed URLs bound to the viewing user; every view is audited.
* Staff views mask personal data; revealing it is a separate audited call.
* Logs mask NIK, phone, e-mail, account numbers and bearer tokens.
* Production start-up refuses: missing encryption keys, default JWT secret, SQLite, LLM routes violating the privacy gate.

## Scaling notes

* Workers scale horizontally (`docker compose up --scale worker=N`); the queue guarantees one running job per claim
  (`SELECT … FOR UPDATE SKIP LOCKED` on PostgreSQL).
* OCR dominates CPU time (≈1–2 s per photographed page). A 20-page claim triages in ~15 s on a laptop CPU; GPU
  services (PaddleOCR-VL, RF-DETR, SigLIP) move the bottleneck to the GPU budget — validate with
  `ml/benchmark/throughput.py` (PRD week-4 benchmark).
* Reused-photo search uses pgvector for embeddings and an in-memory pHash scan; at very large volumes add an
  HNSW index on `pages.embedding` and partition the pHash scan by claim date.
