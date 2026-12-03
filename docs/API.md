# CivicSense AI — API Documentation

All authenticated endpoints require `Authorization: Bearer <jwt_token>`. Error responses return structured JSON: `{"error": "...", "status_code": 4xx, "path": "/api/..."}`.

## Health & Authentication
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/health` | Public | Database connectivity, version, complaint count, average latency |
| `POST` | `/api/auth/register` | Public | Register a new `citizen` account (role fixed to `citizen`) |
| `POST` | `/api/auth/login` | Public | Authenticate user and issue signed HS256 JWT token |
| `GET` | `/api/auth/me` | Authenticated | Current authenticated user profile |
| `GET` | `/api/auth/demo-accounts` | Public | Synthetic demo account directory (`enabled: false` when `CIVICSENSE_ENV=production`) |

## Multimodal Analysis, Media & Complaints
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/media/upload?kind=image\|audio` | Authenticated | Validated upload (MIME + magic bytes + 5 MB limit) returning SHA-256 & image analysis |
| `GET` | `/api/media/files/{filename}` | Public | Serve uploaded evidence media safely by basename |
| `POST` | `/api/stt/transcribe` | Authenticated | Whisper-compatible editable transcript pipeline |
| `POST` | `/api/analyze` | Public / Auth | Language detection, translation, classification, priority explanation, nearby cluster check |
| `GET` | `/api/complaints` | Authenticated | Role/jurisdiction-filtered complaints; private notes stripped from citizens |
| `POST` | `/api/complaints` | Authenticated | Submit complaint, generate `CS-YYYY-XXXXXX`, compute matching, link or queue review |
| `PUT` | `/api/complaints/{id}` | Citizen (reopen) / Authority | Status lifecycle update, officer/department assignment, SLA timestamping, priority override |
| `POST` | `/api/complaints/{id}/verify-resolution` | **Supervisor / Admin** | Human-in-the-loop resolution approval, evidence rejection, info request, or reopening |
| `GET` | `/api/complaints/{id}/routing` | Authority | Explainable department routing recommendation |

## Real-Time Citizen Tracking & Notifications
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `WS` | `/api/ws/tracking?token=<jwt>` | Authenticated (JWT) | Real-time WebSocket stream pushing deduplicated `event_id` updates |
| `GET` | `/api/tracking/stream?token=<jwt>` | Authenticated (JWT) | Server-Sent Events fallback stream |
| `GET` | `/api/complaints/my` | Citizen / Auth | Citizen's submitted complaints with search, category, status, sort |
| `GET` | `/api/complaints/{id}/tracking` | Owner / Authority | Full timeline, public action history (PII & `internal_notes` excluded for citizens), evidence |
| `POST` | `/api/complaints/{id}/reopen` | Owner / Authority | Reopen resolved complaint with reason |
| `POST` | `/api/complaints/{id}/feedback` | Owner | Citizen rating + verification confirmation |
| `GET` | `/api/notifications` | Authenticated | User notification history |
| `PUT` | `/api/notifications/{id}/read` | Authenticated | Mark notification read |

## Collective Incidents, Geospatial, Predictive & Copilot
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/incidents` | Public / Authority | Consolidated incident clusters (citizen names anonymized for public/citizen viewers) |
| `GET` | `/api/incidents/merge-reviews/pending` | Authority | Human-in-the-loop consolidation review queue |
| `POST` | `/api/incidents/merge-reviews/{review_id}/decide` | Authority | `approve`, `reject`, `merge`, or `separate` cluster review + live broadcast |
| `POST` | `/api/incidents/{id}/separate-complaint` | Authority | Split mistakenly linked complaint while keeping full history |
| `PUT` | `/api/incidents/{id}` | Authority | Update incident status, assignment, or justified priority override |
| `GET` | `/api/geospatial` | Authority | Ward hotspots, markers, and department boundary polygons |
| `GET` | `/api/predictive` | Authority | Category forecasts, risk windows, staffing recommendations |
| `GET` | `/api/digital-twin` | Authority | Live grid congestion & severity simulation |
| `POST` | `/api/copilot` | Authority | RAG-grounded Authority AI Copilot with KB source citations |

## SLA & Field Officer Operations
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/sla/monitor` | Authority | Jurisdiction-scoped SLA status, remaining hours, and escalation items |
| `PUT` | `/api/sla/policies` | Admin | Configure category × priority SLA targets & business hours/holidays |
| `POST` | `/api/sla/evaluate` | Authority | Trigger SLA evaluation cycle (supports `simulated_hours_ahead` in testing) |
| `POST` | `/api/sla/{complaint_id}/delay` | Authority | Record justified delay notice and revised ETA |
| `POST` | `/api/sla/escalations/{id}/ack` | Authority | Acknowledge SLA escalation |
| `GET` | `/api/field/tasks` | Authority | Field officer mobile task queue ordered by escalation & priority |
| `POST` | `/api/field/inspections` | Authority | Record inspection remarks, GPS, photos, status updates |
| `POST` | `/api/field/sync` | Authority | Batch offline queue synchronization with idempotency (`client_mutation_id`) & conflicts |

## Administration & Governance
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/admin` | Admin | System health (DB version, Postgres extensions, live table counts, latency, backups), audit & AI logs |
| `PUT` | `/api/admin` | Admin | Update AI matching thresholds & priority scoring weights |
| `POST` | `/api/admin/users` | Admin | Provision citizen, officer, supervisor, or admin accounts |
| `POST` | `/api/admin/backup` | Admin | Create SHA-256 verified JSON database snapshot in `backend/backups/` |
| `POST` | `/api/admin/demo-reset` | Admin (Dev-Only) | Reset synthetic `is_demo = 1` records cleanly; returns `403` in production and preserves all `is_demo = 0` live records |
