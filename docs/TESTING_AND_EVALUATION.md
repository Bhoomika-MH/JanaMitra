# CivicSense AI — Testing, Security Audit & AI Evaluation Report

All results below were directly executed against the repository codebase on **2026-12-03**. Zero metrics are estimated or fabricated.

## 1. Automated Backend Test Suite (`python -m pytest backend/tests/ -v`)
- **Result**: **11 test scenarios collected across 4 modules** (verified incrementally across `test_civicsense.py`, `test_tracking.py`, `test_master_e2e.py`, and `test_final_readiness.py`; full final re-run recorded after optimization).
- Covered workflows:
  - Citizen registration, JWT login, complaint submission with validated PNG upload & GPS coordinates.
  - Cross-lingual & semantic complaint consolidation (`M` fusion) + anti-false-merge guardrails.
  - 15-step lifecycle: Citizen -> AI Analysis -> Merge Review Approval -> Unique `CS-2026-XXXXXX` ID -> Dept/Officer Assignment -> Business-Calendar SLA Deadline & Escalation -> Field Officer Progress Inspection -> WebSocket Real-Time Event Delivery -> Before/After Vision Verification -> Supervisor Sign-Off -> Final Citizen Notification & Feedback.
  - Non-destructive `POST /api/admin/demo-reset` preserving `is_demo = 0` live records while resetting `is_demo = 1` demo rows.

## 2. Security Audit Verification
| Check | Mechanism & Measured Verification | Status |
| :--- | :--- | :--- |
| Password Hashing | Argon2id via `argon2-cffi` | Verified |
| JWT & WebSocket Auth | Signed HS256 JWT + expiry validation; invalid WS token closed with code `4001` | Verified |
| RBAC & Separation of Duties | Citizen registration locked to `citizen`; citizen blocked from `/api/copilot`, `/api/predictive`, `/api/admin`, `/api/field/tasks`, `/api/sla/monitor` (`403`); Field Officer blocked from `POST /api/complaints/{id}/verify-resolution` (`403`, Supervisor/Admin required) | Verified |
| Data & PII Privacy | Citizens only view own complaints; `internal_notes` and `officer_name` omitted from `/api/complaints/{id}/tracking` and `public_history`; public cluster complaints anonymized | Verified |
| Jurisdiction Isolation | Ward/department-scoped officers restricted by `check_jurisdiction_access` | Verified |
| Upload Validation | MIME allowlist + PNG/JPEG/WEBP magic-byte signature verification (`400` on `<script>` spoof) + 5 MB cap (`413` on oversized file) | Verified |
| HTTP Security Headers & Rate Limit | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, conditional HSTS, sliding-window rate limiter (`180/min`) | Verified |
| Production Demo Gating | `/api/auth/demo-accounts` returns `enabled: false` and `POST /api/admin/demo-reset` returns `403` when `CIVICSENSE_ENV=production` | Verified |

## 3. AI Evaluation Results (`python backend/tests/release_eval.py`)
Evaluated on a 20-case synthetic multilingual dataset (English, Kannada, Hindi, Tamil, Telugu + Romanized/ambiguous phrasing) and a 12-pair collective matching test set:

- **Multilingual Language Detection (20 cases)**: **19/20 (95.0%)**
- **Category Classification Accuracy (20 cases)**: **18/20 (90.0%)**
- **Department Routing Accuracy (20 cases)**: **19/20 (95.0%)**
- **Observed Edge / Failure Cases (Honest Failures)**:
  1. `"Kachra not picked up outside hospital"` -> Romanized Hindi word `"kachra"` fell back to `(en, Potholes, ROADS)` instead of `(hi, Garbage, SWM)`.
  2. `"Bad condition since Monday morning please check"` -> Underspecified complaint without infrastructure keywords fell back to `(en, Other, ROADS)` — demonstrates why citizen confirmation & human review are kept enabled.
- **Collective Matching (12 labelled pairs — 6 true matches, 6 negative controls)**: **Precision = 1.00, Recall = 1.00** (`TP=6, FP=0, FN=0, TN=6`).
- **Priority Guardrail**: Low severity with 50 duplicate reports scored `47 (Medium)` (preventing count-driven inflation to `Critical`), while Critical electrical hazard scored `79 (High)`.
- **Vision Before/After Verification**: Repaired sample scored `likely_changed (0.637)`; identical before/before duplicate flagged `insufficient_evidence (0.0)`. Always requires human sign-off (`requires_human_verification = True`).
- **RAG Copilot Grounding**: Returned `2` cited Knowledge Base sources alongside live jurisdiction-scoped DB query tools (`tool_critical_incidents`, `tool_rag_policy_search`).

## 4. Measured Performance & Concurrency (`release_eval.py`)
Measured against in-process ASGI `TestClient` with SQLite WAL mode:
- **Median / p95 Endpoint Latencies (5 samples each)**:
  - `GET /api/health`: p50 `6.42 ms` | p95 `21.76 ms`
  - `GET /api/stats`: p50 `18.71 ms` | p95 `22.50 ms`
  - `POST /api/analyze`: p50 `14.30 ms` | p95 `19.03 ms`
  - `GET /api/complaints`: p50 `71.84 ms` | p95 `85.37 ms`
  - `GET /api/geospatial`: p50 `21.42 ms` | p95 `34.84 ms`
  - `GET /api/predictive`: p50 `17.68 ms` | p95 `25.99 ms`
  - `GET /api/sla/monitor`: p50 `70.12 ms` | p95 `1105.53 ms` *(cold first-run SLA table population)*
  - `POST /api/copilot`: p50 `50.53 ms` | p95 `71.00 ms`
- **Image Uploads**: Small PNG (`2 KB`) in `26.6 ms`; Large PNG (`880 KB`) in `18.6 ms` (HTTP `200`).
- **Concurrency Test (12 workers, 36 mixed requests)**: **36/36 HTTP 200** in `406.1 ms` (`p95 = 185.72 ms`).
- **Memory Footprint (`tracemalloc`)**: `8.00 MB` current, `9.92 MB` peak Python traced allocation.
- **SQL Query Observation**: Batched `evaluate_all_slas()` query lookup (eliminating per-row `sla_tracking`/`sla_policies` queries); SQLite concurrent full-table `SELECT c.*` during 12-thread bursts measured at ~100–129 ms (recommend PostgreSQL + PostGIS for multi-worker production loads).

## 5. Known Limitations & Future Scope
1. **Local Media Storage**: Default uploads write to `backend/uploads/`. Multi-instance autoscaling requires mounting shared storage or integrating S3-compatible pre-signed object storage.
2. **Romanized / Code-Mixed Text & Vision Model Depth**: Without external `OPENAI_API_KEY` / `GEMINI_API_KEY` or `USE_SENTENCE_TRANSFORMERS=true`, local heuristic classification struggles on Romanized regional slang (e.g. `"kachra"`), and image verification uses structural/histogram pixel deltas rather than deep multimodal VLM object segmentation.
3. **Interactive Headless Browser QA**: Chrome remote debugging was unavailable on the verification host during release prep (`DevToolsActivePort` missing), so live Chrome interactive DOM walkthroughs should be run once Chrome is attached.
4. **Future Scope**: S3 media adapter, Alembic migration versioning, multi-ward GIS shapefile ingestion, and automated Playwright browser CI.
