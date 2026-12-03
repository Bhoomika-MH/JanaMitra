-- CivicSense AI — Migration 003: SLA Management, Automatic Escalation, and Field Officer Mobile Inspections

CREATE TABLE IF NOT EXISTS sla_policies (
    id SERIAL PRIMARY KEY,
    category TEXT NOT NULL,
    priority_level TEXT NOT NULL CHECK (priority_level IN ('Critical', 'High', 'Medium', 'Low')),
    response_target_hours DOUBLE PRECISION NOT NULL DEFAULT 4.0,
    resolution_target_hours DOUBLE PRECISION NOT NULL DEFAULT 24.0,
    reminder_before_hours DOUBLE PRECISION NOT NULL DEFAULT 2.0,
    working_days JSONB NOT NULL DEFAULT '["Mon","Tue","Wed","Thu","Fri","Sat"]'::jsonb,
    work_start_hour INTEGER NOT NULL DEFAULT 8,
    work_end_hour INTEGER NOT NULL DEFAULT 20,
    holidays JSONB NOT NULL DEFAULT '[]'::jsonb,
    escalation_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(category, priority_level)
);

CREATE TABLE IF NOT EXISTS sla_tracking (
    id SERIAL PRIMARY KEY,
    complaint_id INTEGER UNIQUE REFERENCES complaints(id) ON DELETE CASCADE,
    incident_id INTEGER REFERENCES incidents(id) ON DELETE SET NULL,
    policy_id INTEGER REFERENCES sla_policies(id) ON DELETE SET NULL,
    response_due_at TIMESTAMPTZ NOT NULL,
    resolution_due_at TIMESTAMPTZ NOT NULL,
    responded_at TIMESTAMPTZ,
    resolved_at TIMESTAMPTZ,
    sla_status TEXT NOT NULL DEFAULT 'On Track' CHECK (sla_status IN ('On Track', 'Due Soon', 'Overdue', 'Escalated', 'Met')),
    escalation_level INTEGER NOT NULL DEFAULT 0,
    delay_reason TEXT NOT NULL DEFAULT '',
    revised_resolution_at TIMESTAMPTZ,
    last_evaluated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS sla_escalations (
    id SERIAL PRIMARY KEY,
    sla_tracking_id INTEGER NOT NULL REFERENCES sla_tracking(id) ON DELETE CASCADE,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    incident_id INTEGER REFERENCES incidents(id) ON DELETE SET NULL,
    level INTEGER NOT NULL CHECK (level IN (1, 2, 3)),
    notified_role TEXT NOT NULL,
    notified_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    reason TEXT NOT NULL,
    acknowledged BOOLEAN NOT NULL DEFAULT FALSE,
    acknowledged_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS officer_inspections (
    id SERIAL PRIMARY KEY,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    incident_id INTEGER REFERENCES incidents(id) ON DELETE SET NULL,
    officer_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    client_mutation_id TEXT UNIQUE,
    base_updated_at TEXT NOT NULL DEFAULT '',
    gps_lat DOUBLE PRECISION,
    gps_lng DOUBLE PRECISION,
    remarks TEXT NOT NULL DEFAULT '',
    evidence_urls JSONB NOT NULL DEFAULT '[]'::jsonb,
    work_status TEXT NOT NULL DEFAULT '',
    sync_status TEXT NOT NULL DEFAULT 'synced',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_sla_tracking_status ON sla_tracking (sla_status, escalation_level);
CREATE INDEX IF NOT EXISTS idx_sla_escalations_complaint ON sla_escalations (complaint_id, level);
CREATE INDEX IF NOT EXISTS idx_officer_inspections_complaint ON officer_inspections (complaint_id, created_at DESC);
