# Janamitra — Civic Grievance Intelligence & Operations Platform

> **"Your Voice. Our Responsibility. A Smarter City."**

Janamitra is a digital friend of citizens—a full-stack, multilingual civic intelligence platform connecting **Citizens**, **Field Officers**, **Municipal Authorities / Supervisors**, and **Administrators** on a unified database with real-time tracking, AI complaint consolidation, SLA enforcement, mobile-first field execution, Impact & What-If Simulations, and human-in-the-loop resolution verification.

## Key Modules

1. **Collective Complaint Intelligence** (`backend/app/services/ai_engine.py`, `backend/app/routers/incidents.py`)
   - Semantic text embeddings (384-d Sentence Transformers compatible + multilingual concept/character fallback), geodesic proximity (`PostGIS` / Haversine), category, timestamp, and context fusion.
   - Prevents false merges from similar wording far away or unrelated issues at identical locations; sends uncertain matches (`0.48 <= M < 0.68`) to an officer review queue (`approve`, `reject`, `merge`, `separate`) preserving all original complaint records.
2. **Multimodal & Multilingual AI Reporting** (`src/pages/CitizenApp.tsx`, `backend/app/routers/complaints.py`)
   - Supports **English, Kannada, Hindi, Tamil, and Telugu**, voice dictation + Whisper-compatible audio STT, camera/image upload inspection, explainable priority scoring (`0–100`), and citizen review/editing before filing.
3. **Real-Time Citizen Tracking & Notifications** (`backend/app/services/realtime.py`, `tracking_service.py`, `src/components/ComplaintTrackingView.tsx`)
   - Unique tracking IDs (`CS-2026-XXXXXX`), 8-stage visual lifecycle + exceptional statuses (`Needs Information`, `Rejected`, `Reopened`, `Cancelled`), live updates via **WebSocket -> SSE -> polling** fallback with duplicate-event protection and strict PII / private-note isolation.
4. **SLA Management & 3-Level Escalation** (`backend/app/services/sla_service.py`, `backend/app/routers/sla.py`)
   - Category × priority business-calendar deadlines (working days, work hours, holidays), background & on-demand evaluation triggering Level 1 (Officer), Level 2 (Supervisor), and Level 3 (Department Admin) alerts without auto-closing unresolved issues.
5. **Field Officer Mobile Execution & Offline Sync** (`src/pages/FieldOfficerApp.tsx`, `backend/app/routers/field.py`)
   - Priority/SLA-sorted tasks, Google Maps navigation links, interactive field checklist, GPS check-in, camera photo uploads, offline draft storage, and idempotent queue sync (`client_mutation_id` + conflict detection).
6. **AI-Assisted Resolution Verification** (`backend/app/services/vision_verify.py`, `src/pages/AuthorityDashboard.tsx`)
   - Compares before/after repair images (`pixel_mad`, `center_roi_delta`, `edge_delta`, histogram shift) with transparent limitations; enforces separation of duties so only a `supervisor` or `admin` can approve/reject final closure.
7. **Global Theme Switching** (`src/lib/theme.tsx`, `src/components/ThemeToggle.tsx`, `src/index.css`)
   - Persistent `Light`, `Dark`, and `System` theme support across all pages, charts, forms, and Leaflet maps.

## Quick Start (Local Development)

### Prerequisites
- Node.js 20+ and npm
- Python 3.11+

### 1. Configure Environment
```bash
cp .env.example .env
```
By default, leaving `DATABASE_URL` empty runs zero-config local SQLite with automatic schema initialization and clearly labelled synthetic hackathon demo data (`is_demo = 1`).

### 2. Install & Run
```powershell
npm install
python -m pip install -r backend/requirements.txt

# Terminal 1 — FastAPI Backend
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Vite Frontend
npm run dev
```

Open `http://127.0.0.1:5173/`.

## Production Docker Compose

```bash
cp .env.example .env
# Edit .env: set CIVICSENSE_ENV=production, strong JWT_SECRET_KEY, POSTGRES_PASSWORD, CORS_ORIGINS
docker compose up -d --build
```

## Documentation Index
- [Architecture, Workflow & Database ER Diagram](docs/ARCHITECTURE.md)
- [REST, WebSocket & SSE API Reference](docs/API.md)
- [Production Deployment, Migrations & Backups](docs/DEPLOYMENT.md)
- [AI Evaluation, Performance & Security Testing Report](docs/TESTING_AND_EVALUATION.md)

## Verification Commands

```powershell
python backend/scripts/migrate.py
python -m pytest backend/tests/ -v
python backend/tests/release_eval.py
npm run lint
npm run build
```
