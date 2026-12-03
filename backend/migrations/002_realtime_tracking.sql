-- CivicSense AI — Migration 002: Real-Time Citizen Complaint Tracking System
-- Adds unique tracking IDs, public vs private progress history, incident status history,
-- expected resolution dates, progress photos, and notification deduplication keys.

ALTER TABLE complaints ADD COLUMN IF NOT EXISTS tracking_id TEXT UNIQUE;
ALTER TABLE complaints ADD COLUMN IF NOT EXISTS expected_resolution_at TIMESTAMPTZ;
ALTER TABLE complaints ADD COLUMN IF NOT EXISTS internal_notes TEXT NOT NULL DEFAULT '';
ALTER TABLE complaints ADD COLUMN IF NOT EXISTS reopen_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE complaints ADD COLUMN IF NOT EXISTS last_public_update TEXT NOT NULL DEFAULT '';
ALTER TABLE complaints ADD COLUMN IF NOT EXISTS progress_photos JSONB DEFAULT '[]'::jsonb;
ALTER TABLE complaints ADD COLUMN IF NOT EXISTS ai_processed_at TIMESTAMPTZ;
ALTER TABLE complaints ADD COLUMN IF NOT EXISTS dept_assigned_at TIMESTAMPTZ;
ALTER TABLE complaints ADD COLUMN IF NOT EXISTS officer_assigned_at TIMESTAMPTZ;
ALTER TABLE complaints ADD COLUMN IF NOT EXISTS work_started_at TIMESTAMPTZ;
ALTER TABLE complaints ADD COLUMN IF NOT EXISTS resolution_submitted_at TIMESTAMPTZ;
ALTER TABLE complaints ADD COLUMN IF NOT EXISTS verified_at TIMESTAMPTZ;

ALTER TABLE status_history ADD COLUMN IF NOT EXISTS is_public BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE status_history ADD COLUMN IF NOT EXISTS event_type TEXT NOT NULL DEFAULT 'status_change';
ALTER TABLE status_history ADD COLUMN IF NOT EXISTS department_name TEXT NOT NULL DEFAULT '';
ALTER TABLE status_history ADD COLUMN IF NOT EXISTS evidence_url TEXT NOT NULL DEFAULT '';

ALTER TABLE notifications ADD COLUMN IF NOT EXISTS event_key TEXT NOT NULL DEFAULT '';
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS evidence_url TEXT NOT NULL DEFAULT '';

CREATE TABLE IF NOT EXISTS incident_status_history (
    id SERIAL PRIMARY KEY,
    incident_id INTEGER NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    from_status TEXT NOT NULL DEFAULT '',
    to_status TEXT NOT NULL,
    changed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    actor_role TEXT NOT NULL DEFAULT 'officer',
    department_name TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    is_public BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_complaints_tracking_id ON complaints (tracking_id);
CREATE INDEX IF NOT EXISTS idx_status_history_complaint_public ON status_history (complaint_id, is_public, created_at);
CREATE INDEX IF NOT EXISTS idx_incident_history_inc ON incident_status_history (incident_id, created_at);
CREATE INDEX IF NOT EXISTS idx_notifications_dedup ON notifications (user_id, complaint_id, event_key);
