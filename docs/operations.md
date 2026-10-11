# Operations runbook

## Processes

| Process | Command | Scale |
| --- | --- | --- |
| API | `uvicorn app.main:app --workers 2` | stateless, behind a load balancer |
| Pipeline worker | `python -m app.pipeline.worker` | N replicas; one running job per claim is guaranteed |
| Temporal worker (optional) | `python -m app.pipeline.temporal_app` | with `PIPELINE_BACKEND=temporal` |

Health: `GET /api/v1/health` (liveness), `GET /api/v1/health/ready` (database, storage, AI configuration).

## Database migrations

Production / docker: `AUTO_CREATE_SCHEMA=false`; the API container runs `alembic upgrade head` before starting
(workers retry until the schema exists). After changing `app/models.py`:
`alembic revision --autogenerate -m "describe change"`, review the file (custom types such as `app.db.Vector(768)`
must keep their arguments), commit, deploy. A database created earlier with `AUTO_CREATE_SCHEMA=true` is adopted
with `alembic stamp head`.

## Jobs and failures

* Jobs: `INTAKE` (live checklist while the customer uploads), `TRIAGE` (full pipeline), `WEBHOOK`, `CORE_PUSH`.
* Retries: exponential backoff (10 s … 10 min), `JOB_MAX_ATTEMPTS` (default 5; webhooks 8, core push 10).
* A crashed worker's job is re-queued when its lease (`JOB_LEASE_SECONDS`) expires.
* After the last retry a claim goes to the **manual** queue (`/queues/manual`): status TRIAGED, no recommendation,
  `pipeline_error` explains the failing step. Fix the cause and press "Re-run pipeline".
* AI outages degrade instead of failing: OCR service down → PP-OCRv6 fallback; LLM down → rules + templates;
  core system down → cached policy (flagged).

## SLA

The worker checks SLAs every minute. A breached claim is marked, gets +30 priority and an audit event; it sorts to
the top of every queue. The clock pauses while the claim waits for the customer.

## Configuration changes (claims ops)

1. Admin → Rule tables / Checklists / Settings → edit → **Save draft**.
2. **Run tests** (every rule table embeds test cases; add one for each change).
3. **Publish** — refused if any cell has a syntax error or a test fails. The previous version is archived.
4. Rollback = publish an older version again. Recommendations store the versions they used.

SIU users may edit and publish the `red_flags` and `integrity` tables.

## Model updates

| Model | How to update | Activation |
| --- | --- | --- |
| Page classifier head | `ml/page_classifier/export_pages.py` → `train.py` | file `backend/models/page_classifier_head.npz`, restart workers |
| Damage RF-DETR-Seg | `ml/damage_seg/build_coco.py` → `prelabel_sam.py` → `train_rfdetr.py` → `evaluate.py` | `DAMAGE_WEIGHTS_PATH`, `DAMAGE_CLASS_MAP_PATH`, restart |
| Fraud LightGBM | `ml/fraud/train_lightgbm.py` (monthly) | `backend/models/fraud_lgbm.txt`, restart |
| LLM model / prompt | change `LLM_ROUTES` / prompt version; run `ml/eval/run_prompt_evals.py` — must pass the gate | restart |

## Keys

* Generate: `python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())"`.
* Rotate the master key: set the new key as `MASTER_KEY`, the old one as `MASTER_KEY_PREVIOUS`, restart. New data
  uses the new key; old data stays readable. Re-encrypt in the background before removing the previous key.
* `BLIND_INDEX_KEY` must not change without recomputing the NIK / phone / bank / address hashes.

## Backups

PostgreSQL (PITR) and the object store must be backed up together and stay in Indonesia. Restores need the
encryption keys of the backup period.

## Useful queries

* Failed jobs: `SELECT kind, claim_id, attempts, last_error FROM jobs WHERE status='FAILED' ORDER BY finished_at DESC;`
* Slowest steps: `GET /claims/{id}/timeline` → `pipeline_runs[].steps[].ms`
* Price-list gaps (weekly): `GET /admin/reports/price-list-gaps`
* Training data: `GET /admin/training/corrections` (contains personal data; admin only, audited)
