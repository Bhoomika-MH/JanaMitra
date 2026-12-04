# Janamitra Architecture

> **"Your Voice. Our Responsibility. A Smarter City."**

## High-Level System Architecture

- **Frontend SPA (`src/`)**: React 19 + TypeScript + Vite 7 + Tailwind CSS v4 + Recharts + Leaflet. Supports global `Light / Dark / System` theming via CSS custom properties and `ThemeProvider`. Role-segmented UI workspaces:
  - Public Landing & Auth Modal (`src/App.tsx`)
  - Citizen App & Real-Time Tracker (`src/pages/CitizenApp.tsx`, `src/components/ComplaintTrackingView.tsx`)
  - Authority Command Centre (`src/pages/AuthorityDashboard.tsx`)
  - Field Officer Mobile App (`src/pages/FieldOfficerApp.tsx`)
  - Admin Governance Console (`src/pages/AdminDashboard.tsx`)
- **Backend API (`backend/app/`)**: FastAPI ASGI service with custom `SecurityAndMetricsMiddleware` (sliding-window rate limiting, security headers, latency metrics), Argon2 password hashing, JWT auth + RBAC + ward/department jurisdiction guards, and a thread-safe `RealtimeTrackingHub` pub/sub broker for WebSocket and SSE streams.
- **Database Layer (`backend/app/database.py`, `backend/migrations/`)**: Dual-backend SQL abstraction targeting **PostgreSQL + PostGIS + pgvector** in cloud production and **SQLite (WAL mode)** locally.

## System Workflow Diagram

```mermaid
flowchart TD
    A["Citizen (Web / Voice / Camera / GPS)"] -->|"/api/stt/transcribe + /api/media/upload + /api/analyze"| B["Multimodal & Multilingual AI Engine"]
    B -->|"Citizen edits & confirms"| C["POST /api/complaints (Assign Tracking ID CS-YYYY-XXXXXX)"]
    C -->|"Semantic Embedding + PostGIS Geo + Context Match"| D{"Match Score M"}
    D -->|"M >= 0.68"| E["Auto-Consolidate into Incident Cluster"]
    D -->|"0.48 <= M < 0.68"| F["Human Merge Review Queue (Officer Decides)"]
    D -->|"M < 0.48"| G["Standalone Tracked Report"]
    C -->|"Initial SLA Policy"| H["SLA Engine (Business Calendar Deadlines)"]
    E --> I["Authority Command Centre (Assign Dept & Officer)"]
    F --> I
    G --> I
    I -->|"Real-Time WebSocket / SSE"| J["Field Officer App (Offline Queue + GPS + Checklist)"]
    J -->|"Upload After-Repair Photo"| K["AI Before/After Vision Comparison"]
    K -->|"Supervisor/Admin Sign-off Required"| L["Verification Review (Approve / Reject / Reopen)"]
    L -->|"Broadcast Update + Notification"| M["Citizen Tracking Timeline & Feedback"]
    H -->|"Level 1/2/3 Timer"| N["Escalation Alerts (Never Auto-Closes)"]
```

## Database Entity-Relationship Diagram

```mermaid
erDiagram
    DEPARTMENTS ||--o{ USERS : employs
    DEPARTMENTS ||--o{ CATEGORIES : owns
    DEPARTMENTS ||--o{ INCIDENTS : handles
    DEPARTMENTS ||--o{ COMPLAINTS : assigned_to
    USERS ||--o{ COMPLAINTS : submits
    INCIDENTS ||--o{ COMPLAINTS : consolidates
    COMPLAINTS ||--o{ STATUS_HISTORY : logs
    INCIDENTS ||--o{ INCIDENT_STATUS_HISTORY : logs
    COMPLAINTS ||--o{ INCIDENT_MERGE_REVIEWS : candidate
    INCIDENTS ||--o{ INCIDENT_MERGE_REVIEWS : target
    SLA_POLICIES ||--o{ SLA_TRACKING : configures
    COMPLAINTS ||--|| SLA_TRACKING : measured_by
    SLA_TRACKING ||--o{ SLA_ESCALATIONS : triggers
    COMPLAINTS ||--o{ OFFICER_INSPECTIONS : recorded_for
    COMPLAINTS ||--o{ RESOLUTION_EVIDENCE : verified_by
    COMPLAINTS ||--o{ FEEDBACK : rated_by
    COMPLAINTS ||--o{ NOTIFICATIONS : notifies

    USERS {
        int id PK
        string name
        string email
        string role
        string ward
        int department_id FK
        int is_active
    }
    INCIDENTS {
        int id PK
        string title
        string category
        string status
        int priority_score
        string priority_level
        string ward
        int complaint_count
        int department_id FK
        int is_demo
    }
    COMPLAINTS {
        int id PK
        string tracking_id
        string title
        string category
        string severity
        string status
        int priority_score
        string ward
        float lat
        float lng
        int citizen_id FK
        int department_id FK
        int incident_id FK
        int is_demo
    }
    SLA_TRACKING {
        int id PK
        int complaint_id FK
        string response_due_at
        string resolution_due_at
        string sla_status
        int escalation_level
    }
    RESOLUTION_EVIDENCE {
        int id PK
        int complaint_id FK
        string before_url
        string after_url
        float ai_change_score
        string ai_status
        int human_verified
    }
```
