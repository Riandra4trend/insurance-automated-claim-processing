# Privacy, compliance and model governance

This is an engineering control map, not legal advice. The data protection impact assessment (DPIA) required before
the pilot must be completed with the insurer's legal, compliance and DPO functions.

## UU PDP (Law 27/2022) — controls in the system

| Topic | Control | Where |
| --- | --- | --- |
| Data minimisation | KTP religion, marital status and occupation are never extracted and are redacted from stored OCR text; only fields needed for the claim are kept | `extract/specs.py`, `pipeline/steps._redact_ktp` |
| Specific personal data | Health claims (P1) are feature-flagged off; medical documents would be PII steps under the privacy gate | `HEALTH_CLAIMS_ENABLED`, `llm/privacy.py` |
| Security of processing | AES-256-GCM field encryption, envelope-encrypted files, blind indexes, TLS at the edge, RBAC, signed media URLs | `security/`, `storage.py` |
| Accountability | Audit event for every document / page view, PII reveal, field change, decision, rule change, export and login | `services/audit.py`, `/admin/audit` |
| Logging | Personal data masked in logs | `logging_setup.py` |
| Processors / transfers | LLM steps that see personal data must use the Gemini paid tier or self-hosted Qwen3.5; the free tier (prompts may be used to improve Google's products) is blocked for real data. Using a foreign cloud model is a cross-border transfer — prefer self-hosted Qwen3.5 for PII steps unless the DPIA concludes otherwise | `llm/privacy.py`, `LLM_ROUTES` |
| Data residency | Deploy database, object storage, workers and model servers in an Indonesian region; keep backups in-country | deployment |
| Retention | Claim records follow the insurer's retention policy; files are soft-deleted (evidence) — implement scheduled purge per policy | operations |
| Data subject requests | Access: customer status view; correction: officer corrections with audit; deletion must respect insurance record-keeping obligations | API / operations |

## Automated decision-making and fairness

* A human makes every final decision. The fraud score can route a claim to investigation; it can never decline it.
  Declines always need supervisor sign-off by a different person (four-eyes).
* "Likely not covered" is explained with the exact rule, version and evidence; customer decline letters are drafts
  reviewed by a human before sending.
* No religion, ethnicity or similar attributes are used as features (religion is not even stored). The supervised
  fraud model uses only the documented feature list (`services/fraud_model.FEATURES`).
* Region-level features (labour rates, peer groups) can proxy for protected attributes: monitor override rates,
  referral rates and SIU hit rates per region in the dashboard data and review quarterly.
* Rubber-stamping risk: the recommendation is hidden until the officer opens the evidence (early pilot setting), a
  random sample of decisions is flagged for supervisor QA, and override rates are tracked per recommendation status.

## OJK expectations (IT risk / consumer protection) — supporting evidence

* Change management for rules: versioned decision tables, mandatory tests before publishing, who/when recorded.
* Model governance: model and rule versions stored per recommendation; 50-case evaluation set per LLM prompt with a
  gate (`ml/eval`); damage-model business accuracy report (`ml/damage_seg/evaluate.py --business`); monthly fraud
  model retraining on SIU outcomes.
* Operational resilience: queued intake keeps accepting uploads when AI services are down; retries with backoff;
  failed automation falls back to manual processing with a visible queue.

## DPIA checklist (pre-pilot)

- [ ] Processing purposes and lawful basis documented per data category (identity, vehicle, bank, photos, health)
- [ ] LLM routing decision per step (paid tier vs self-hosted) signed off; cross-border transfer assessment
- [ ] Encryption keys in a KMS/HSM; rotation procedure tested (`MASTER_KEY_PREVIOUS`)
- [ ] Access review of roles; Keycloak MFA for staff
- [ ] Retention schedule and purge job for files / extracted data
- [ ] Customer notice (privacy notice in the portal) covering automated assessment and human review
- [ ] Bias monitoring plan (region, vehicle age, channel) and escalation owner
- [ ] Incident response for data breach (72-hour notification obligations)
