"""Idempotent database migration and verification runner for PostgreSQL (PostGIS+pgvector) and SQLite."""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import MIGRATIONS_DIR, settings  # noqa: E402
from app.database import db  # noqa: E402

MIGRATION_FILES = (
    "001_initial_postgis_pgvector.sql",
    "002_realtime_tracking.sql",
    "003_sla_field_verification.sql",
)


def main() -> int:
    print(f"CivicSense Migration Runner (engine={'postgres' if db.use_postgres else 'sqlite'})")
    if db.use_postgres:
        with db.connection() as conn:
            with conn.cursor() as cur:
                for fname in MIGRATION_FILES:
                    path = MIGRATIONS_DIR / fname
                    if path.exists():
                        print(f"  Applying {fname}...")
                        cur.execute(path.read_text(encoding="utf-8"))
        ext_rows = db.query_all("SELECT extname FROM pg_extension ORDER BY extname")
        print("  Installed Postgres extensions:", [r["extname"] for r in ext_rows])
    else:
        print(f"  SQLite path: {settings.SQLITE_PATH}")
        # Trigger additive tracking migrations idempotently
        db._apply_sqlite_tracking_migrations()

    tables = ["departments", "users", "categories", "incidents", "complaints", "status_history", "sla_policies", "sla_tracking", "sla_escalations", "officer_inspections", "resolution_evidence", "notifications", "audit_logs", "ai_decision_logs"]
    for t in tables:
        cnt = (db.query_one(f"SELECT COUNT(*) AS c FROM {t}") or {}).get("c", 0)
        print(f"  [OK] {t:<25} rows={cnt}")
    print("Migration & schema verification complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
