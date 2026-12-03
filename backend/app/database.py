"""Database abstraction supporting PostgreSQL (PostGIS + pgvector) and local SQLite fallback."""
from __future__ import annotations

import json
import logging
import math
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Generator

from .config import settings
from .security import hash_password

_db_logger = logging.getLogger("civicsense.db")

try:
    import psycopg2
    import psycopg2.extras
except ImportError:  # pragma: no cover
    psycopg2 = None


def _iso_days_ago(days: int, hours: int = 0) -> str:
    dt = datetime.now(timezone.utc) - timedelta(days=days, hours=hours)
    return dt.isoformat()


class Database:
    def __init__(self) -> None:
        self.use_postgres = bool(settings.DATABASE_URL and psycopg2 is not None)
        self._sqlite_path = settings.SQLITE_PATH
        self.slow_queries: list[dict[str, Any]] = []
        self._init_schema_and_seed()

    @contextmanager
    def connection(self) -> Generator[Any, None, None]:
        if self.use_postgres:
            conn = psycopg2.connect(settings.DATABASE_URL)
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
        else:
            conn = sqlite3.connect(self._sqlite_path, check_same_thread=False, timeout=15.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA synchronous = NORMAL;")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _adapt_sql(self, sql: str) -> str:
        if self.use_postgres:
            return sql.replace("?", "%s")
        return sql

    def query_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        t0 = time.perf_counter()
        adapted = self._adapt_sql(sql)
        with self.connection() as conn:
            if self.use_postgres:
                with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                    cur.execute(adapted, params)
                    rows = [dict(r) for r in cur.fetchall()]
            else:
                cur = conn.execute(adapted, params)
                rows = [dict(r) for r in cur.fetchall()]
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        if elapsed_ms > 100.0:
            _db_logger.warning("Slow DB query (%.1f ms): %s", elapsed_ms, sql[:120])
            self.slow_queries.append({"ms": round(elapsed_ms, 2), "sql": sql[:140]})
            if len(self.slow_queries) > 50:
                self.slow_queries = self.slow_queries[-50:]
        return rows

    def query_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        rows = self.query_all(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        adapted = self._adapt_sql(sql)
        with self.connection() as conn:
            if self.use_postgres:
                with conn.cursor() as cur:
                    cur.execute(adapted, params)
                    return cur.rowcount
            else:
                cur = conn.execute(adapted, params)
                return cur.rowcount

    def insert(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        adapted = self._adapt_sql(sql)
        with self.connection() as conn:
            if self.use_postgres:
                if "RETURNING" not in adapted.upper():
                    adapted = adapted.rstrip(";") + " RETURNING id"
                with conn.cursor() as cur:
                    cur.execute(adapted, params)
                    row = cur.fetchone()
                    return int(row[0]) if row else 0
            else:
                cur = conn.execute(adapted, params)
                return int(cur.lastrowid or 0)

    def _init_schema_and_seed(self) -> None:
        if self.use_postgres:
            # In PostgreSQL, migrations/001 and 002 should be applied;
            # check if departments exists and apply migrations if missing.
            existing = self.query_one(
                "SELECT to_regclass('public.departments') AS tbl"
            )
            if not existing or not existing.get("tbl"):
                from .config import MIGRATIONS_DIR

                for fname in (
                    "001_initial_postgis_pgvector.sql",
                    "002_realtime_tracking.sql",
                    "003_sla_field_verification.sql",
                ):
                    sql_path = MIGRATIONS_DIR / fname
                    if sql_path.exists():
                        with self.connection() as conn:
                            with conn.cursor() as cur:
                                cur.execute(sql_path.read_text(encoding="utf-8"))
        else:
            with self.connection() as conn:
                conn.execute("PRAGMA journal_mode = WAL;")
                conn.executescript(SQLITE_SCHEMA)
            self._apply_sqlite_tracking_migrations()

        count = self.query_one("SELECT COUNT(*) AS cnt FROM departments")
        if count and int(count["cnt"]) == 0:
            self._seed_initial_data()
        self._backfill_tracking_ids()
        self._seed_sla_and_verification_defaults()

    def _seed_sla_and_verification_defaults(self) -> None:
        pol_cnt = self.query_one("SELECT COUNT(*) AS cnt FROM sla_policies")
        if pol_cnt and int(pol_cnt["cnt"]) == 0:
            defaults = [
                ("Default", "Critical", 2.0, 12.0, 1.0, '["Mon","Tue","Wed","Thu","Fri","Sat","Sun"]', 0, 24),
                ("Default", "High", 4.0, 24.0, 3.0, '["Mon","Tue","Wed","Thu","Fri","Sat"]', 8, 20),
                ("Default", "Medium", 12.0, 48.0, 6.0, '["Mon","Tue","Wed","Thu","Fri","Sat"]', 8, 20),
                ("Default", "Low", 24.0, 72.0, 12.0, '["Mon","Tue","Wed","Thu","Fri"]', 9, 18),
                ("Potholes", "Critical", 2.0, 24.0, 2.0, '["Mon","Tue","Wed","Thu","Fri","Sat"]', 8, 20),
                ("Drainage", "Critical", 2.0, 12.0, 1.5, '["Mon","Tue","Wed","Thu","Fri","Sat","Sun"]', 0, 24),
                ("Electricity", "Critical", 0.5, 4.0, 0.5, '["Mon","Tue","Wed","Thu","Fri","Sat","Sun"]', 0, 24),
                ("Water Supply", "High", 4.0, 24.0, 3.0, '["Mon","Tue","Wed","Thu","Fri","Sat"]', 8, 20),
            ]
            for cat, pri, resp_h, res_h, rem_h, wdays, sh, eh in defaults:
                self.insert(
                    """INSERT INTO sla_policies (category, priority_level, response_target_hours,
                       resolution_target_hours, reminder_before_hours, working_days, work_start_hour, work_end_hour)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (cat, pri, resp_h, res_h, rem_h, wdays, sh, eh),
                )

        # Ensure AI verification config keys exist
        for k, v, cat, desc in [
            ("verify_min_change_score", "0.25", "verification", "Minimum visual delta score for likely_changed classification"),
            ("verify_duplicate_threshold", "0.025", "verification", "Pixel delta below which after-photo is flagged as potential duplicate"),
        ]:
            if not self.query_one("SELECT id FROM app_config WHERE key = ?", (k,)):
                self.insert(
                    "INSERT INTO app_config (key, value, category, description) VALUES (?, ?, ?, ?)",
                    (k, v, cat, desc),
                )

    def _apply_sqlite_tracking_migrations(self) -> None:
        alter_stmts = [
            ("complaints", "tracking_id", "ALTER TABLE complaints ADD COLUMN tracking_id TEXT"),
            ("complaints", "expected_resolution_at", "ALTER TABLE complaints ADD COLUMN expected_resolution_at TEXT"),
            ("complaints", "internal_notes", "ALTER TABLE complaints ADD COLUMN internal_notes TEXT NOT NULL DEFAULT ''"),
            ("complaints", "reopen_count", "ALTER TABLE complaints ADD COLUMN reopen_count INTEGER NOT NULL DEFAULT 0"),
            ("complaints", "last_public_update", "ALTER TABLE complaints ADD COLUMN last_public_update TEXT NOT NULL DEFAULT ''"),
            ("complaints", "progress_photos", "ALTER TABLE complaints ADD COLUMN progress_photos TEXT NOT NULL DEFAULT '[]'"),
            ("complaints", "ai_processed_at", "ALTER TABLE complaints ADD COLUMN ai_processed_at TEXT"),
            ("complaints", "dept_assigned_at", "ALTER TABLE complaints ADD COLUMN dept_assigned_at TEXT"),
            ("complaints", "officer_assigned_at", "ALTER TABLE complaints ADD COLUMN officer_assigned_at TEXT"),
            ("complaints", "work_started_at", "ALTER TABLE complaints ADD COLUMN work_started_at TEXT"),
            ("complaints", "resolution_submitted_at", "ALTER TABLE complaints ADD COLUMN resolution_submitted_at TEXT"),
            ("complaints", "verified_at", "ALTER TABLE complaints ADD COLUMN verified_at TEXT"),
            ("status_history", "is_public", "ALTER TABLE status_history ADD COLUMN is_public INTEGER NOT NULL DEFAULT 1"),
            ("status_history", "event_type", "ALTER TABLE status_history ADD COLUMN event_type TEXT NOT NULL DEFAULT 'status_change'"),
            ("status_history", "department_name", "ALTER TABLE status_history ADD COLUMN department_name TEXT NOT NULL DEFAULT ''"),
            ("status_history", "evidence_url", "ALTER TABLE status_history ADD COLUMN evidence_url TEXT NOT NULL DEFAULT ''"),
            ("notifications", "event_key", "ALTER TABLE notifications ADD COLUMN event_key TEXT NOT NULL DEFAULT ''"),
            ("feedback", "evidence_url", "ALTER TABLE feedback ADD COLUMN evidence_url TEXT NOT NULL DEFAULT ''"),
        ]
        with self.connection() as conn:
            cols_cache: dict[str, set[str]] = {}
            for tbl, col, stmt in alter_stmts:
                if tbl not in cols_cache:
                    rows = conn.execute(f"PRAGMA table_info({tbl})").fetchall()
                    cols_cache[tbl] = {r[1] for r in rows}
                if col not in cols_cache[tbl]:
                    conn.execute(stmt)
            conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_complaints_tracking_id ON complaints(tracking_id)")

    def _backfill_tracking_ids(self) -> None:
        missing = self.query_all("SELECT id, created_at FROM complaints WHERE tracking_id IS NULL OR tracking_id = ''")
        for r in missing:
            yr = str(r.get("created_at") or "2026")[:4]
            if not yr.isdigit():
                yr = "2026"
            tid = f"CS-{yr}-{int(r['id']):06d}"
            self.execute("UPDATE complaints SET tracking_id = ? WHERE id = ?", (tid, r["id"]))

    def _seed_initial_data(self) -> None:
        # 1. Departments + Bengaluru Ward Jurisdiction Polygons (verified Bengaluru ward centres)
        ward_polygons = {
            "Ward 151 — Koramangala": [
                [12.924, 77.612], [12.946, 77.612], [12.946, 77.638], [12.924, 77.638]
            ],
            "Ward 80 — Indiranagar": [
                [12.966, 77.628], [12.988, 77.628], [12.988, 77.654], [12.966, 77.654]
            ],
            "Ward 150 — Bellandur": [
                [12.915, 77.662], [12.942, 77.662], [12.942, 77.692], [12.915, 77.692]
            ],
            "Ward 174 — HSR Layout": [
                [12.902, 77.626], [12.924, 77.626], [12.924, 77.655], [12.902, 77.655]
            ],
            "Ward 84 — Whitefield": [
                [12.958, 77.732], [12.986, 77.732], [12.986, 77.765], [12.958, 77.765]
            ],
            "Ward 21 — Hebbal": [
                [13.025, 77.578], [13.050, 77.578], [13.050, 77.606], [13.025, 77.606]
            ],
            "Ward 65 — Malleshwaram": [
                [12.994, 77.558], [13.016, 77.558], [13.016, 77.584], [12.994, 77.584]
            ],
            "Ward 111 — Shivajinagar": [
                [12.976, 77.592], [12.996, 77.592], [12.996, 77.616], [12.976, 77.616]
            ],
        }

        depts = [
            ("BBMP Roads & Infrastructure", "ROADS", "All Wards", "Rajesh Kumar", 14, 48, "roads@bbmp.gov.in"),
            ("BBMP Storm Water Drains", "SWD", "All Wards", "Anitha Rao", 10, 24, "swd@bbmp.gov.in"),
            ("BWSSB Water Supply", "BWSSB", "All Wards", "Suresh Babu", 12, 24, "grievance@bwssb.gov.in"),
            ("BESCOM Electricity", "BESCOM", "All Wards", "Vikram Shetty", 16, 12, "helpdesk@bescom.gov.in"),
            ("BBMP Solid Waste Mgmt", "SWM", "All Wards", "Meena Devi", 18, 24, "swm@bbmp.gov.in"),
            ("BBMP Street Lighting", "LIGHTS", "All Wards", "Kiran Gowda", 8, 36, "lights@bbmp.gov.in"),
            ("Traffic & Public Safety", "SAFETY", "All Wards", "Inspector Arjun Nair", 20, 6, "safety@btp.gov.in"),
            ("BBMP Parks & Horticulture", "PARKS", "All Wards", "Lakshmi Narayan", 6, 72, "parks@bbmp.gov.in"),
        ]
        dept_ids: dict[str, int] = {}
        for name, code, jur, officer, cnt, sla, email in depts:
            did = self.insert(
                """INSERT INTO departments (name, code, jurisdiction, jurisdiction_geojson, officer_name, officer_count, sla_hours, email)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (name, code, jur, json.dumps(ward_polygons), officer, cnt, sla, email),
            )
            dept_ids[code] = did

        # 2. Users (Citizen, Officer, Supervisor, Admin — Argon2 hashed password123)
        pw_hash = hash_password("password123")
        users = [
            ("Aarav Citizen", "demo@civicsense.in", pw_hash, "citizen", "Ward 151 — Koramangala", None, "+91-9845000001"),
            ("Priya Sharma", "priya@civicsense.in", pw_hash, "citizen", "Ward 151 — Koramangala", None, "+91-9845000002"),
            ("Kiran Gowda", "kiran.kn@civicsense.in", pw_hash, "citizen", "Ward 151 — Koramangala", None, "+91-9845000003"),
            ("Divya Krishnan", "divya.ta@civicsense.in", pw_hash, "citizen", "Ward 151 — Koramangala", None, "+91-9845000004"),
            ("Rajesh Kumar", "officer@bbmp.gov.in", pw_hash, "officer", "All Wards", dept_ids["ROADS"], "+91-9845000101"),
            ("Anitha Rao", "ward151@bbmp.gov.in", pw_hash, "officer", "Ward 151 — Koramangala", dept_ids["SWD"], "+91-9845000102"),
            ("Dr. Kavitha Rao", "supervisor@bbmp.gov.in", pw_hash, "supervisor", "All Wards", None, "+91-9845000201"),
            ("System Administrator", "admin@civicsense.in", pw_hash, "admin", "All Wards", None, "+91-9845000301"),
        ]
        user_ids: dict[str, int] = {}
        for name, email, ph, role, ward, did, phone in users:
            uid = self.insert(
                """INSERT INTO users (name, email, password_hash, role, ward, department_id, phone)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (name, email, ph, role, ward, did, phone),
            )
            user_ids[email] = uid

        # 3. Categories
        cats = [
            ("Potholes", "potholes", "Road craters, damaged asphalt, sinking manholes", "#EF4444", dept_ids["ROADS"], "High"),
            ("Roads", "roads", "Footpath damage, road cave-ins, arterial cracks", "#F59E0B", dept_ids["ROADS"], "Medium"),
            ("Drainage", "drainage", "Clogged storm water drains, sewage overflow, flooding", "#06B6D4", dept_ids["SWD"], "High"),
            ("Water Supply", "water-supply", "Pipeline leaks, contaminated water, supply outage", "#2563EB", dept_ids["BWSSB"], "High"),
            ("Electricity", "electricity", "Transformer sparks, snapped cables, power outages", "#A855F7", dept_ids["BESCOM"], "Critical"),
            ("Garbage", "garbage", "Uncollected waste, overflowing blackspots, illegal dumping", "#10B981", dept_ids["SWM"], "Medium"),
            ("Streetlights", "streetlights", "Dark stretches, broken poles, flickering lamps", "#EAB308", dept_ids["LIGHTS"], "Medium"),
            ("Public Safety", "public-safety", "Unsafe intersections, open electrical pits, accidents", "#F43F5E", dept_ids["SAFETY"], "Critical"),
            ("Parks", "parks", "Fallen branches, damaged park benches, play equipment", "#22C55E", dept_ids["PARKS"], "Low"),
        ]
        for name, slug, desc, color, did, sev in cats:
            self.insert(
                """INSERT INTO categories (name, slug, description, color, department_id, default_severity)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (name, slug, desc, color, did, sev),
            )

        # 4. Knowledge Base (verified SOPs & SLAs for RAG)
        kb_docs = [
            (
                "BBMP Pothole & Arterial Road Repair SLA Charter (2025)",
                "SLA Policy",
                "Critical potholes (>15 cm depth or on arterial roads / school zones / bus corridors) must be barricaded within 4 hours and cold-mix patched within 24 hours. High-priority potholes have a 48-hour SLA. Permanent hot-mix resurfacing requires supervisor sign-off with before-and-after geo-tagged photo evidence.",
                "BBMP Engineering Manual Ch. 4, Sec. 4.2",
                "potholes,roads,sla,repair,safety,school",
            ),
            (
                "BBMP Storm Water Drain (SWD) Monsoon SOP",
                "Monsoon SOP",
                "During pre-monsoon and active rain alerts, clogged primary or secondary drains causing knee-deep waterlogging must be cleared within 12 hours by deploying jetting machines and desilting crews. Recurring waterlogging hotspots (>=3 incidents in 30 days) require structural silt-trap inspection.",
                "BBMP SWD Monsoon Preparedness Circular 2025/18",
                "drainage,flooding,waterlogging,monsoon,swd",
            ),
            (
                "BESCOM Live Wire & Transformer Emergency Protocol",
                "Safety Protocol",
                "Sparking transformers, fallen overhead conductors, or exposed feeder pillars are Priority-1 Critical hazards. Crew dispatch target is 30 minutes for feeder isolation and 4 hours for temporary restoration. Citizen safety perimeter must be cordoned immediately.",
                "BESCOM Safety & Distribution Code Sec. 9.1",
                "electricity,transformer,sparking,outage,bescom,safety",
            ),
            (
                "BWSSB Pipeline Leakage & Contamination Guidelines",
                "Water Policy",
                "Potable water pipeline bursts or sewage cross-contamination must be isolated within 6 hours to prevent waterborne disease and wastage. Water quality chlorine testing is mandatory prior to supply resumption.",
                "BWSSB Citizen Charter & Quality Manual v3",
                "water,pipeline,leakage,contaminated,bwssb",
            ),
            (
                "Solid Waste Blackspot Elimination & Collection Rule",
                "Sanitation",
                "Overflowing secondary collection points or market garbage blackspots must be cleared within 12 hours. Repeat dumping spots require marshals and CCTV monitoring under SWM Bye-Laws 2020.",
                "BBMP SWM Bye-Laws 2020 Rule 14",
                "garbage,waste,sanitation,blackspot,swm",
            ),
            (
                "CivicSense AI Governance & Human-in-the-Loop Policy",
                "AI Governance",
                "AI matching scores (M), priority scores (0-100), and before/after resolution verifications are advisory only. Uncertain matches (0.48 <= M < 0.68) and uncertain resolution evidence MUST be reviewed by an authorised officer or supervisor. Officers overriding AI recommendations must log a written justification.",
                "CivicSense AI Ethics & Audit Standard v1.2",
                "ai,governance,override,audit,verification,merge",
            ),
        ]
        from .services.ai_engine import embed_text

        for title, cat, content, src, tags in kb_docs:
            emb_json = json.dumps(embed_text(f"{title} {content} {tags}"))
            self.insert(
                """INSERT INTO knowledge_base (title, category, content, source, tags, embedding)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (title, cat, content, src, tags, emb_json),
            )

        # 5. App Config (Matching Thresholds, Priority Weights, Model Config)
        configs = [
            ("match_threshold_merge", "0.68", "matching", "Auto-consolidation threshold M (>= merges into existing incident cluster)"),
            ("match_threshold_review", "0.48", "matching", "Human-review threshold M (between review and merge goes to officer queue)"),
            ("weight_semantic", "0.40", "matching", "Weight for Sentence-Transformer semantic cosine similarity"),
            ("weight_geo", "0.25", "matching", "Weight for PostGIS/geodesic spatial proximity"),
            ("weight_category", "0.15", "matching", "Weight for category & department compatibility"),
            ("weight_time", "0.10", "matching", "Weight for temporal window proximity"),
            ("weight_context", "0.10", "matching", "Weight for language & incident context overlap"),
            ("prio_w_safety", "0.30", "priority", "Priority weight: Safety severity"),
            ("prio_w_impact", "0.20", "priority", "Priority weight: Public impact"),
            ("prio_w_reports", "0.15", "priority", "Priority weight: Corroborating report volume"),
            ("prio_w_duration", "0.15", "priority", "Priority weight: Duration open (SLA aging)"),
            ("prio_w_infra", "0.10", "priority", "Priority weight: Infrastructure criticality"),
            ("prio_w_confidence", "0.10", "priority", "Priority weight: Evidence & AI confidence"),
            ("llm_model", "RAG Copilot + Validated Civic Tools v3 (GPT/Gemini compatible)", "models", "Active Authority Copilot engine"),
            ("embedding_model", "MiniLM-L6-v2 / Multilingual Semantic Encoder (384-d)", "models", "Active semantic embedding engine"),
            ("stt_model", "Whisper Multilingual + Web Speech API (en/kn/hi/ta/te)", "models", "Active speech-to-text pipeline"),
        ]
        for k, v, cat, desc in configs:
            self.insert(
                "INSERT INTO app_config (key, value, category, description) VALUES (?, ?, ?, ?)",
                (k, v, cat, desc),
            )

        dept_names: dict[int, str] = {did: name for name, _c, _j, _o, _cnt, _s, _e in depts for did in [dept_ids[_c]]}
        self._seed_demo_records(user_ids, dept_ids, dept_names)

    def reset_demo_dataset(self) -> dict[str, int]:
        """Safely reset ONLY synthetic demo rows (is_demo = 1), leaving live records (is_demo = 0) untouched."""
        demo_comp_ids = [int(r["id"]) for r in self.query_all("SELECT id FROM complaints WHERE is_demo = 1")]
        demo_inc_ids = [int(r["id"]) for r in self.query_all("SELECT id FROM incidents WHERE is_demo = 1")]

        if demo_inc_ids:
            inc_ph = ",".join("?" for _ in demo_inc_ids)
            # Never break or cascade onto live citizen complaints linked to a demo cluster
            self.execute(
                f"UPDATE complaints SET incident_id = NULL WHERE is_demo = 0 AND incident_id IN ({inc_ph})",
                tuple(demo_inc_ids),
            )
            self.execute(f"DELETE FROM incident_status_history WHERE incident_id IN ({inc_ph})", tuple(demo_inc_ids))
            self.execute(f"DELETE FROM notifications WHERE incident_id IN ({inc_ph})", tuple(demo_inc_ids))
            self.execute(f"DELETE FROM ai_decision_logs WHERE incident_id IN ({inc_ph})", tuple(demo_inc_ids))

        if demo_comp_ids:
            cmp_ph = ",".join("?" for _ in demo_comp_ids)
            for tbl in (
                "sla_escalations",
                "sla_tracking",
                "resolution_evidence",
                "incident_merge_reviews",
                "status_history",
                "notifications",
                "feedback",
                "officer_inspections",
                "assignments",
                "work_orders",
                "ai_decision_logs",
            ):
                self.execute(f"DELETE FROM {tbl} WHERE complaint_id IN ({cmp_ph})", tuple(demo_comp_ids))
            self.execute(f"DELETE FROM complaints WHERE id IN ({cmp_ph})", tuple(demo_comp_ids))

        if demo_inc_ids:
            inc_ph = ",".join("?" for _ in demo_inc_ids)
            self.execute(f"DELETE FROM incidents WHERE id IN ({inc_ph})", tuple(demo_inc_ids))

        depts_all = self.query_all("SELECT id, name, code FROM departments")
        dept_ids = {r["code"]: int(r["id"]) for r in depts_all}
        dept_names = {int(r["id"]): r["name"] for r in depts_all}

        pw_hash = hash_password("password123")
        demo_users_meta = [
            ("Aarav Citizen", "demo@civicsense.in", "citizen", "Ward 151 — Koramangala", None, "+91-9845000001"),
            ("Priya Sharma", "priya@civicsense.in", "citizen", "Ward 151 — Koramangala", None, "+91-9845000002"),
            ("Kiran Gowda", "kiran.kn@civicsense.in", "citizen", "Ward 151 — Koramangala", None, "+91-9845000003"),
            ("Divya Krishnan", "divya.ta@civicsense.in", "citizen", "Ward 151 — Koramangala", None, "+91-9845000004"),
            ("Rajesh Kumar", "officer@bbmp.gov.in", "officer", "All Wards", dept_ids.get("ROADS"), "+91-9845000101"),
            ("Anitha Rao", "ward151@bbmp.gov.in", "officer", "Ward 151 — Koramangala", dept_ids.get("SWD"), "+91-9845000102"),
            ("Dr. Kavitha Rao", "supervisor@bbmp.gov.in", "supervisor", "All Wards", None, "+91-9845000201"),
            ("System Administrator", "admin@civicsense.in", "admin", "All Wards", None, "+91-9845000301"),
        ]
        user_ids: dict[str, int] = {}
        for name, email, role, ward, did, phone in demo_users_meta:
            existing = self.query_one("SELECT id FROM users WHERE LOWER(email) = ?", (email,))
            if existing:
                user_ids[email] = int(existing["id"])
            else:
                user_ids[email] = self.insert(
                    """INSERT INTO users (name, email, password_hash, role, ward, department_id, phone)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (name, email, pw_hash, role, ward, did, phone),
                )

        counts = self._seed_demo_records(user_ids, dept_ids, dept_names)
        live_left = int((self.query_one("SELECT COUNT(*) AS c FROM complaints WHERE is_demo = 0") or {}).get("c", 0))
        return {**counts, "live_preserved": live_left}

    def _seed_demo_records(
        self,
        user_ids: dict[str, int],
        dept_ids: dict[str, int],
        dept_names: dict[int, str],
    ) -> dict[str, int]:
        # 6. Consolidated Incidents (Synthetic Demo Data clearly marked is_demo=1)
        inc_rows = [
            (
                "Cluster: Koramangala 80ft Road Storm Drain Overflow & Waterlogging",
                "3 citizen reports indicate blocked storm water grate near Sony World Junction causing knee-deep waterlogging during peak hours.",
                "Drainage",
                "In Progress",
                88,
                "Critical",
                {"safety": 92, "publicImpact": 90, "reports": 76, "duration": 78, "infrastructure": 86, "confidence": 91},
                12.9364,
                77.6266,
                "80ft Road, Sony World Signal, Koramangala",
                "Ward 151 — Koramangala",
                3,
                1400,
                dept_ids["SWD"],
                user_ids["ward151@bbmp.gov.in"],
                "Anitha Rao",
                _iso_days_ago(3),
                _iso_days_ago(0, 4),
            ),
            (
                "Cluster: Bellandur Outer Ring Road Transformer Sparking & Outage",
                "Repeated voltage spikes and sparks from feeder pillar near EcoSpace bus stop affecting 600+ commuters and residences.",
                "Electricity",
                "Assigned",
                91,
                "Critical",
                {"safety": 96, "publicImpact": 90, "reports": 72, "duration": 84, "infrastructure": 92, "confidence": 89},
                12.9279,
                77.6762,
                "ORR Service Road near EcoSpace, Bellandur",
                "Ward 150 — Bellandur",
                2,
                950,
                dept_ids["BESCOM"],
                user_ids["officer@bbmp.gov.in"],
                "Vikram Shetty",
                _iso_days_ago(2),
                _iso_days_ago(0, 2),
            ),
            (
                "Cluster: Indiranagar 100ft Road Dark Streetlight Stretch",
                "Four consecutive LED poles unlit near CMH Road Metro entrance creating pedestrian safety risk after 7 PM.",
                "Streetlights",
                "Open",
                68,
                "High",
                {"safety": 74, "publicImpact": 72, "reports": 60, "duration": 70, "infrastructure": 64, "confidence": 86},
                12.9784,
                77.6408,
                "100ft Road near CMH Signal, Indiranagar",
                "Ward 80 — Indiranagar",
                2,
                520,
                dept_ids["LIGHTS"],
                None,
                "Kiran Gowda",
                _iso_days_ago(8),
                _iso_days_ago(1),
            ),
            (
                "Cluster: HSR Sector 2 Potable Pipeline Leakage",
                "Clean water gushing from main distribution valve near 27th Main Road for 5 days.",
                "Water Supply",
                "Resolved",
                76,
                "High",
                {"safety": 72, "publicImpact": 86, "reports": 64, "duration": 68, "infrastructure": 88, "confidence": 90},
                12.9121,
                77.6446,
                "27th Main Rd, Sector 2, HSR Layout",
                "Ward 174 — HSR Layout",
                2,
                680,
                dept_ids["BWSSB"],
                user_ids["officer@bbmp.gov.in"],
                "Suresh Babu",
                _iso_days_ago(10),
                _iso_days_ago(2),
            ),
        ]
        inc_ids: list[int] = []
        for row in inc_rows:
            iid = self.insert(
                """INSERT INTO incidents (title, summary, category, status, priority_score, priority_level,
                   priority_factors, lat, lng, address, ward, complaint_count, affected_population,
                   department_id, assigned_officer_id, officer_name, first_report, latest_report, is_demo)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)""",
                (
                    row[0], row[1], row[2], row[3], row[4], row[5],
                    json.dumps(row[6]), row[7], row[8], row[9], row[10],
                    row[11], row[12], row[13], row[14], row[15], row[16], row[17],
                ),
            )
            inc_ids.append(iid)

        # 7. Demo Complaints across past 24 days (real records in DB, clearly labelled is_demo=1)
        demo_complaints = [
            ("Knee-deep drain overflow at Sony World signal", "Storm water drain completely blocked near Sony World junction; dirty water entering footpath and slowing traffic.", "English", "en", "Drainage", "Critical", "In Progress", 88, "Critical", 12.9364, 77.6266, "80ft Road, Sony World Signal", "Ward 151 — Koramangala", user_ids["demo@civicsense.in"], "Aarav Citizen", "demo@civicsense.in", dept_ids["SWD"], "Anitha Rao", inc_ids[0], 0.91, 3, ""),
            ("ಸೋನಿ ವರ್ಲ್ಡ್ ಸಿಗ್ನಲ್ ಹತ್ತಿರ ಚರಂಡಿ ನೀರು ತುಂಬಿದೆ", "80 ಫೀಟ್ ರಸ್ತೆಯಲ್ಲಿ ಮಳೆ ನೀರು ನಿಂತಿದೆ, ವಾಹನಗಳಿಗೆ ತೊಂದರೆ ಆಗುತ್ತಿದೆ.", "Kannada", "kn", "Drainage", "High", "In Progress", 84, "Critical", 12.9366, 77.6269, "Sony World Junction, 80ft Rd", "Ward 151 — Koramangala", user_ids["kiran.kn@civicsense.in"], "Kiran Gowda", "kiran.kn@civicsense.in", dept_ids["SWD"], "Anitha Rao", inc_ids[0], 0.87, 2, "Waterlogging on 80ft Road near Sony World signal causing traffic disruption."),
            ("सोनी वर्ल्ड सिग्नल के पास नाला ओवरफ्लो हो रहा है", "दो दिन से गंदा पानी सड़क पर बह रहा है, पैदल चलना मुश्किल है।", "Hindi", "hi", "Drainage", "High", "In Progress", 82, "Critical", 12.9361, 77.6264, "Near Sony World Bus Stop", "Ward 151 — Koramangala", user_ids["priya@civicsense.in"], "Priya Sharma", "priya@civicsense.in", dept_ids["SWD"], "Anitha Rao", inc_ids[0], 0.85, 1, "Drain overflowing onto road near Sony World bus stop for two days."),
            ("Transformer sparking near EcoSpace bus stop", "Heavy sparks and burning smell from BESCOM transformer pillar on Bellandur ORR service road.", "English", "en", "Electricity", "Critical", "Assigned", 91, "Critical", 12.9279, 77.6762, "ORR Service Rd, EcoSpace", "Ward 150 — Bellandur", user_ids["priya@civicsense.in"], "Priya Sharma", "priya@civicsense.in", dept_ids["BESCOM"], "Vikram Shetty", inc_ids[1], 0.93, 2, ""),
            ("Power voltage fluctuation and sparks at EcoSpace", "Frequent voltage surges and sparking wires near EcoSpace gate.", "English", "en", "Electricity", "High", "Assigned", 86, "Critical", 12.9282, 77.6765, "EcoSpace Gate 2, Bellandur", "Ward 150 — Bellandur", user_ids["demo@civicsense.in"], "Aarav Citizen", "demo@civicsense.in", dept_ids["BESCOM"], "Vikram Shetty", inc_ids[1], 0.84, 1, ""),
            ("Four streetlights out near CMH Road Metro", "Stretch of 100ft road is pitch dark at night; women commuters feel unsafe.", "English", "en", "Streetlights", "High", "Submitted", 72, "High", 12.9784, 77.6408, "100ft Rd, Indiranagar Metro", "Ward 80 — Indiranagar", user_ids["demo@civicsense.in"], "Aarav Citizen", "demo@civicsense.in", dept_ids["LIGHTS"], "Kiran Gowda", inc_ids[2], 0.88, 8, ""),
            ("Broken street lamp poles on Indiranagar 100ft Rd", "Streetlights have been off for over a week near CMH junction.", "English", "en", "Streetlights", "Medium", "Under Review", 68, "High", 12.9788, 77.6411, "CMH Rd Crossing, Indiranagar", "Ward 80 — Indiranagar", user_ids["divya.ta@civicsense.in"], "Divya Krishnan", "divya.ta@civicsense.in", dept_ids["LIGHTS"], "Kiran Gowda", inc_ids[2], 0.79, 6, ""),
            ("Major water pipe burst on 27th Main HSR", "Potable water wasting onto road continuously since Tuesday morning.", "English", "en", "Water Supply", "High", "Resolved", 76, "High", 12.9121, 77.6446, "27th Main Rd, HSR Sector 2", "Ward 174 — HSR Layout", user_ids["demo@civicsense.in"], "Aarav Citizen", "demo@civicsense.in", dept_ids["BWSSB"], "Suresh Babu", inc_ids[3], 0.90, 10, ""),
            ("Garbage blackspot overflowing behind Whitefield Market", "Rotting waste uncollected for 4 days attracting stray dogs and foul odour.", "English", "en", "Garbage", "High", "Submitted", 67, "High", 12.9698, 77.7499, "ITPL Main Rd, Whitefield", "Ward 84 — Whitefield", user_ids["priya@civicsense.in"], "Priya Sharma", "priya@civicsense.in", dept_ids["SWM"], "Meena Devi", None, None, 4, ""),
            ("Caved-in footpath slab near Hebbal Flyover", "Pedestrians forced onto main ring road due to broken drain cover slab.", "English", "en", "Roads", "High", "Under Review", 74, "High", 13.0358, 77.5970, "Hebbal Ring Rd Junction", "Ward 21 — Hebbal", user_ids["kiran.kn@civicsense.in"], "Kiran Gowda", "kiran.kn@civicsense.in", dept_ids["ROADS"], "Rajesh Kumar", None, None, 9, ""),
            ("Deep crater pothole outside Malleshwaram 8th Cross school", "School buses and two-wheelers skidding on water-filled crater.", "English", "en", "Potholes", "Critical", "Submitted", 83, "Critical", 13.0031, 77.5684, "8th Cross, Malleshwaram", "Ward 65 — Malleshwaram", user_ids["demo@civicsense.in"], "Aarav Citizen", "demo@civicsense.in", dept_ids["ROADS"], "Rajesh Kumar", None, None, 5, ""),
            ("Open sewage manhole in Shivajinagar market lane", "Uncovered manhole posing immediate fall hazard near bus stand.", "English", "en", "Public Safety", "Critical", "Assigned", 89, "Critical", 12.9857, 77.6057, "Russell Market Rd, Shivajinagar", "Ward 111 — Shivajinagar", user_ids["divya.ta@civicsense.in"], "Divya Krishnan", "divya.ta@civicsense.in", dept_ids["SAFETY"], "Inspector Arjun Nair", None, None, 2, ""),
            ("Blocked roadside drain near Koramangala 4th Block Park", "Stagnant drain water smelling foul after yesterday evening rain.", "English", "en", "Drainage", "Medium", "Under Review", 58, "Medium", 12.9341, 77.6285, "Koramangala 4th Block", "Ward 151 — Koramangala", user_ids["demo@civicsense.in"], "Aarav Citizen", "demo@civicsense.in", dept_ids["SWD"], "Anitha Rao", None, None, 1, ""),
            ("Fallen tree branch blocking Sankey Tank walkway", "Large branch fell during windstorm; jogging track partially blocked.", "English", "en", "Parks", "Low", "Resolved", 38, "Low", 13.0094, 77.5735, "Sankey Tank Park, Malleshwaram", "Ward 65 — Malleshwaram", user_ids["priya@civicsense.in"], "Priya Sharma", "priya@civicsense.in", dept_ids["PARKS"], "Lakshmi Narayan", None, None, 14, ""),
            ("Uneven road surface after trenching in Indiranagar 12th Main", "Backfill settled creating dangerous step on two-wheeler lane.", "English", "en", "Roads", "High", "Submitted", 71, "High", 12.9718, 77.6389, "12th Main, Indiranagar", "Ward 80 — Indiranagar", user_ids["kiran.kn@civicsense.in"], "Kiran Gowda", "kiran.kn@civicsense.in", dept_ids["ROADS"], "Rajesh Kumar", None, None, 18, ""),
            ("Overflowing garbage bin near Bellandur Lake road", "Daily collection missed for 3 days near apartment entrance.", "English", "en", "Garbage", "Medium", "Resolved", 54, "Medium", 12.9295, 77.6721, "Bellandur Lake Rd", "Ward 150 — Bellandur", user_ids["divya.ta@civicsense.in"], "Divya Krishnan", "divya.ta@civicsense.in", dept_ids["SWM"], "Meena Devi", None, None, 21, ""),
        ]
        comp_ids: list[int] = []
        for idx, c in enumerate(demo_complaints):
            (title, desc, lang_name, lang_code, cat, sev, st, pscore, plev, lat, lng, addr, ward, cid, cname, cemail, did, oname, iid, mscore, days_ago, trans) = c
            created = _iso_days_ago(days_ago)
            resolved_at = _iso_days_ago(max(0, days_ago - 2)) if st == "Resolved" else None
            pf = {
                "safety": min(100, pscore + 4),
                "publicImpact": min(100, pscore - 2),
                "reports": 68 if iid else 34,
                "duration": min(100, 30 + days_ago * 6),
                "infrastructure": 82 if cat in ("Electricity", "Water Supply", "Drainage", "Roads") else 64,
                "confidence": 87,
            }
            translated = trans or desc
            res_notes = "BWSSB valve replaced and line pressure verified." if st == "Resolved" else ""
            c_id = self.insert(
                """INSERT INTO complaints (title, description, original_language, language_code, translated_text,
                   category, severity, status, priority_score, priority_level, priority_factors,
                   lat, lng, address, ward, city, citizen_id, citizen_name, citizen_email,
                   department_id, officer_name, ai_summary, ai_confidence, incident_id, match_score,
                   resolution_notes, resolved_at, is_demo, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Bengaluru', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)""",
                (
                    title, desc, lang_name, lang_code, translated,
                    cat, sev, st, pscore, plev, json.dumps(pf),
                    lat, lng, addr, ward, cid, cname, cemail,
                    did, oname, f"{cat} issue in {ward} • {sev} severity • Priority {pscore}/100", 0.87,
                    iid, mscore, res_notes, resolved_at, created, created,
                ),
            )
            comp_ids.append(c_id)
            self.insert(
                """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, actor_name, actor_role, note, is_public, event_type, department_name, created_at)
                   VALUES (?, ?, '', ?, ?, 'citizen', 'Complaint registered via CivicSense Portal', 1, 'complaint_received', '', ?)""",
                (c_id, iid, "Submitted", cname, created),
            )
            dname = dept_names.get(int(did), "") if did else ""
            ai_ts = _iso_days_ago(days_ago, 0)
            self.insert(
                """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, actor_name, actor_role, note, is_public, event_type, department_name, created_at)
                   VALUES (?, ?, 'Submitted', 'AI Processed', 'CivicSense AI Engine', 'system', ?, 1, 'ai_processed', ?, ?)""",
                (c_id, iid, f"AI classified as {cat} ({sev}) and routed to {dname}", dname, ai_ts),
            )
            tid = f"CS-2026-{c_id:06d}"
            exp_res = _iso_days_ago(-2) if st in ("Assigned", "In Progress") else None
            self.execute(
                """UPDATE complaints SET tracking_id = ?, ai_processed_at = ?, dept_assigned_at = ?,
                   officer_assigned_at = ?, work_started_at = ?, resolution_submitted_at = ?,
                   expected_resolution_at = ?, last_public_update = ? WHERE id = ?""",
                (
                    tid,
                    ai_ts,
                    ai_ts if st in ("Assigned", "In Progress", "Resolved") else None,
                    ai_ts if st in ("Assigned", "In Progress", "Resolved") else None,
                    _iso_days_ago(max(0, days_ago - 1)) if st in ("In Progress", "Resolved") else None,
                    resolved_at,
                    exp_res,
                    res_notes or f"Current status: {st}",
                    c_id,
                ),
            )
            if st != "Submitted":
                ev_type = (
                    "resolution_uploaded" if st == "Resolved"
                    else "work_started" if st == "In Progress"
                    else "officer_assigned" if st == "Assigned"
                    else "status_change"
                )
                self.insert(
                    """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, actor_name, actor_role, note, is_public, event_type, department_name, created_at)
                       VALUES (?, ?, 'AI Processed', ?, ?, 'officer', ?, 1, ?, ?, ?)""",
                    (c_id, iid, st, oname, res_notes or f"Updated to {st}", ev_type, dname, _iso_days_ago(max(0, days_ago - 1))),
                )

        # Seed separate incident status history
        for idx_i, inc_id in enumerate(inc_ids):
            inc_row = inc_rows[idx_i]
            self.insert(
                """INSERT INTO incident_status_history (incident_id, from_status, to_status, actor_role, department_name, note, is_public, created_at)
                   VALUES (?, '', ?, 'system', '', ?, 1, ?)""",
                (inc_id, inc_row[3], f"Incident cluster created and tracked under {inc_row[3]}", inc_row[16]),
            )

        # 8. Add one uncertain match in human-review queue (Complaint #13 vs Incident #1)
        if len(comp_ids) >= 13 and inc_ids:
            self.insert(
                """INSERT INTO incident_merge_reviews (complaint_id, candidate_incident_id, match_score,
                   semantic_score, geo_score, geo_distance_m, category_score, time_score, context_score,
                   explanation, status)
                   VALUES (?, ?, 0.56, 0.52, 0.72, 330.0, 1.0, 0.75, 0.55,
                   'Moderate match (M=0.56): Same Drainage category & 330m from Sony World cluster, but located inside 4th Block Park rather than 80ft Road junction. Flagged for officer verification — never auto-merged on proximity alone.',
                   'pending_review')""",
                (comp_ids[12], inc_ids[0]),
            )

        # 9. Add a resolution evidence entry for Resolved complaint #8 (HSR pipeline leak)
        if len(comp_ids) >= 8:
            self.insert(
                """INSERT INTO resolution_evidence (complaint_id, incident_id, before_url, after_url,
                   ai_change_score, ai_visual_diff_summary, ai_status, human_verified, verification_note)
                   VALUES (?, ?, '/api/media/demo/before_pipe.png', '/api/media/demo/after_pipe.png',
                   0.78, 'Visual histogram & edge comparison indicates significant surface restoration (78% structural delta) with standing water cleared. Requires human officer sign-off before final closure.',
                   'likely_changed', 0, 'Pending supervisor visual confirmation')""",
                (comp_ids[7], inc_ids[3]),
            )

        # 10. Notifications & Audit & AI Decision Logs
        self.insert(
            """INSERT INTO notifications (user_id, user_email, title, message, type, complaint_id, incident_id)
               VALUES (?, 'demo@civicsense.in', 'Cluster #1 In Progress',
               'BBMP Storm Water Drains crew dispatched to Sony World Junction (linked to your report).',
               'status', ?, ?)""",
            (user_ids["demo@civicsense.in"], comp_ids[0], inc_ids[0]),
        )
        self.insert(
            """INSERT INTO notifications (user_id, user_email, title, message, type, complaint_id, incident_id)
               VALUES (?, 'demo@civicsense.in', 'Resolution Ready for Verification',
               'Complaint #8 (27th Main HSR pipeline leak) marked Resolved. Please inspect evidence and verify or reopen.',
               'resolution', ?, ?)""",
            (user_ids["demo@civicsense.in"], comp_ids[7], inc_ids[3]),
        )
        self.insert(
            """INSERT INTO ai_decision_logs (model, decision_type, input_summary, output_summary, explanation, confidence, complaint_id, incident_id)
               VALUES ('CivicSense Multimodal & Collective Engine v3', 'Incident Consolidation',
               '3 multilingual drainage reports near Sony World Signal (en, kn, hi)',
               'Consolidated into Incident #1 (M=0.87-0.91), Priority 88/100 (Critical)',
               ?, 0.90, ?, ?)""",
            (json.dumps({"formula": "0.40*semantic + 0.25*geo + 0.15*cat + 0.10*time + 0.10*context", "avg_M": 0.88}), comp_ids[0], inc_ids[0]),
        )
        self.insert(
            """INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details)
               VALUES (?, 'System Seed', 'admin', 'Platform Initialized', 'System', 1,
               'Seeded clearly labelled synthetic demo dataset across 8 Bengaluru wards and 4 RBAC roles.')""",
            (user_ids["admin@civicsense.in"],),
        )
        return {"demo_incidents": len(inc_ids), "demo_complaints": len(comp_ids)}


SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS departments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    code TEXT NOT NULL UNIQUE,
    jurisdiction TEXT NOT NULL DEFAULT 'All Wards',
    jurisdiction_geojson TEXT DEFAULT '{}',
    officer_name TEXT NOT NULL DEFAULT '',
    officer_count INTEGER NOT NULL DEFAULT 5,
    sla_hours INTEGER NOT NULL DEFAULT 48,
    email TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('citizen', 'officer', 'supervisor', 'admin')),
    ward TEXT NOT NULL DEFAULT 'Ward 151 — Koramangala',
    department_id INTEGER REFERENCES departments(id) ON DELETE SET NULL,
    phone TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    slug TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '#2563EB',
    department_id INTEGER REFERENCES departments(id) ON DELETE SET NULL,
    default_severity TEXT NOT NULL DEFAULT 'Medium',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Open',
    priority_score INTEGER NOT NULL DEFAULT 50,
    priority_level TEXT NOT NULL DEFAULT 'Medium',
    priority_factors TEXT DEFAULT '{}',
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    address TEXT NOT NULL DEFAULT '',
    ward TEXT NOT NULL DEFAULT '',
    complaint_count INTEGER NOT NULL DEFAULT 1,
    affected_population INTEGER NOT NULL DEFAULT 100,
    department_id INTEGER REFERENCES departments(id) ON DELETE SET NULL,
    assigned_officer_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    officer_name TEXT NOT NULL DEFAULT '',
    first_report TEXT NOT NULL DEFAULT (datetime('now')),
    latest_report TEXT NOT NULL DEFAULT (datetime('now')),
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS complaints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    original_language TEXT NOT NULL DEFAULT 'English',
    language_code TEXT NOT NULL DEFAULT 'en',
    translated_text TEXT NOT NULL DEFAULT '',
    audio_transcript TEXT NOT NULL DEFAULT '',
    user_confirmed INTEGER NOT NULL DEFAULT 1,
    category TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'Medium',
    status TEXT NOT NULL DEFAULT 'Submitted',
    priority_score INTEGER NOT NULL DEFAULT 50,
    priority_level TEXT NOT NULL DEFAULT 'Medium',
    priority_factors TEXT DEFAULT '{}',
    priority_override_reason TEXT DEFAULT '',
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    address TEXT NOT NULL DEFAULT '',
    ward TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT 'Bengaluru',
    citizen_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    citizen_name TEXT NOT NULL DEFAULT 'Citizen',
    citizen_email TEXT NOT NULL DEFAULT '',
    citizen_phone TEXT NOT NULL DEFAULT '',
    department_id INTEGER REFERENCES departments(id) ON DELETE SET NULL,
    assigned_officer_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    officer_name TEXT NOT NULL DEFAULT '',
    ai_summary TEXT NOT NULL DEFAULT '',
    ai_confidence REAL NOT NULL DEFAULT 0.8,
    extracted_entities TEXT DEFAULT '[]',
    image_url TEXT NOT NULL DEFAULT '',
    image_insight TEXT NOT NULL DEFAULT '',
    audio_insight TEXT NOT NULL DEFAULT '',
    embedding TEXT DEFAULT '[]',
    incident_id INTEGER REFERENCES incidents(id) ON DELETE SET NULL,
    match_score REAL,
    resolution_notes TEXT NOT NULL DEFAULT '',
    resolved_at TEXT,
    tracking_id TEXT UNIQUE,
    expected_resolution_at TEXT,
    internal_notes TEXT NOT NULL DEFAULT '',
    reopen_count INTEGER NOT NULL DEFAULT 0,
    last_public_update TEXT NOT NULL DEFAULT '',
    progress_photos TEXT NOT NULL DEFAULT '[]',
    ai_processed_at TEXT,
    dept_assigned_at TEXT,
    officer_assigned_at TEXT,
    work_started_at TEXT,
    resolution_submitted_at TEXT,
    verified_at TEXT,
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS complaint_media (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    media_type TEXT NOT NULL,
    file_path TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    file_size INTEGER NOT NULL DEFAULT 0,
    sha256 TEXT NOT NULL DEFAULT '',
    vision_analysis TEXT DEFAULT '{}',
    uploaded_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS incident_merge_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    candidate_incident_id INTEGER REFERENCES incidents(id) ON DELETE SET NULL,
    candidate_complaint_id INTEGER REFERENCES complaints(id) ON DELETE SET NULL,
    match_score REAL NOT NULL,
    semantic_score REAL NOT NULL,
    geo_score REAL NOT NULL,
    geo_distance_m REAL NOT NULL DEFAULT 0,
    category_score REAL NOT NULL,
    time_score REAL NOT NULL,
    context_score REAL NOT NULL DEFAULT 0.5,
    explanation TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending_review',
    reviewed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    review_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    reviewed_at TEXT
);

CREATE TABLE IF NOT EXISTS assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id INTEGER REFERENCES complaints(id) ON DELETE CASCADE,
    incident_id INTEGER REFERENCES incidents(id) ON DELETE CASCADE,
    department_id INTEGER REFERENCES departments(id) ON DELETE SET NULL,
    officer_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    assigned_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    recommended_department_id INTEGER REFERENCES departments(id) ON DELETE SET NULL,
    recommendation_reason TEXT NOT NULL DEFAULT '',
    alternative_departments TEXT DEFAULT '[]',
    override_reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending_approval',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id INTEGER REFERENCES complaints(id) ON DELETE CASCADE,
    incident_id INTEGER REFERENCES incidents(id) ON DELETE CASCADE,
    from_status TEXT NOT NULL DEFAULT '',
    to_status TEXT NOT NULL,
    changed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    actor_name TEXT NOT NULL DEFAULT '',
    actor_role TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    is_public INTEGER NOT NULL DEFAULT 1,
    event_type TEXT NOT NULL DEFAULT 'status_change',
    department_name TEXT NOT NULL DEFAULT '',
    evidence_url TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS incident_status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id INTEGER NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    from_status TEXT NOT NULL DEFAULT '',
    to_status TEXT NOT NULL,
    changed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    actor_role TEXT NOT NULL DEFAULT 'officer',
    department_name TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    is_public INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS resolution_evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    incident_id INTEGER REFERENCES incidents(id) ON DELETE SET NULL,
    before_url TEXT NOT NULL DEFAULT '',
    after_url TEXT NOT NULL DEFAULT '',
    ai_change_score REAL NOT NULL DEFAULT 0,
    ai_visual_diff_summary TEXT NOT NULL DEFAULT '',
    ai_status TEXT NOT NULL DEFAULT 'uncertain_needs_human_review',
    human_verified INTEGER NOT NULL DEFAULT 0,
    verified_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    verification_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    verified_at TEXT
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    user_email TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    type TEXT NOT NULL DEFAULT 'status',
    complaint_id INTEGER REFERENCES complaints(id) ON DELETE CASCADE,
    incident_id INTEGER REFERENCES incidents(id) ON DELETE CASCADE,
    is_read INTEGER NOT NULL DEFAULT 0,
    event_key TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    citizen_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    citizen_email TEXT NOT NULL DEFAULT '',
    rating INTEGER NOT NULL,
    comment TEXT NOT NULL DEFAULT '',
    verified INTEGER NOT NULL DEFAULT 1,
    reopen_reason TEXT NOT NULL DEFAULT '',
    evidence_url TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS knowledge_base (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'Policy',
    content TEXT NOT NULL,
    source TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '',
    embedding TEXT DEFAULT '[]',
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS copilot_conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT 'Copilot Session',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS copilot_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL REFERENCES copilot_conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    sources TEXT DEFAULT '[]',
    tools_used TEXT DEFAULT '[]',
    structured_data TEXT DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS work_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id INTEGER REFERENCES incidents(id) ON DELETE CASCADE,
    complaint_id INTEGER REFERENCES complaints(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    department_id INTEGER REFERENCES departments(id) ON DELETE SET NULL,
    recommended_actions TEXT DEFAULT '[]',
    missing_information TEXT DEFAULT '[]',
    draft_text TEXT NOT NULL,
    estimated_crew TEXT NOT NULL DEFAULT '',
    sla_deadline TEXT,
    status TEXT NOT NULL DEFAULT 'draft_pending_approval',
    approved_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    approved_at TEXT
);

CREATE TABLE IF NOT EXISTS ai_decision_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    model TEXT NOT NULL,
    decision_type TEXT NOT NULL,
    input_summary TEXT NOT NULL,
    output_summary TEXT NOT NULL,
    explanation TEXT DEFAULT '{}',
    confidence REAL NOT NULL DEFAULT 0.0,
    complaint_id INTEGER REFERENCES complaints(id) ON DELETE SET NULL,
    incident_id INTEGER REFERENCES incidents(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    actor TEXT NOT NULL,
    actor_role TEXT NOT NULL DEFAULT 'system',
    action TEXT NOT NULL,
    entity TEXT NOT NULL,
    entity_id INTEGER,
    details TEXT NOT NULL DEFAULT '',
    ip_address TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS app_config (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    value TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'general',
    description TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sla_policies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,
    priority_level TEXT NOT NULL,
    response_target_hours REAL NOT NULL DEFAULT 4.0,
    resolution_target_hours REAL NOT NULL DEFAULT 24.0,
    reminder_before_hours REAL NOT NULL DEFAULT 2.0,
    working_days TEXT NOT NULL DEFAULT '["Mon","Tue","Wed","Thu","Fri","Sat"]',
    work_start_hour INTEGER NOT NULL DEFAULT 8,
    work_end_hour INTEGER NOT NULL DEFAULT 20,
    holidays TEXT NOT NULL DEFAULT '[]',
    escalation_enabled INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(category, priority_level)
);

CREATE TABLE IF NOT EXISTS sla_tracking (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id INTEGER UNIQUE REFERENCES complaints(id) ON DELETE CASCADE,
    incident_id INTEGER REFERENCES incidents(id) ON DELETE SET NULL,
    policy_id INTEGER REFERENCES sla_policies(id) ON DELETE SET NULL,
    response_due_at TEXT NOT NULL,
    resolution_due_at TEXT NOT NULL,
    responded_at TEXT,
    resolved_at TEXT,
    sla_status TEXT NOT NULL DEFAULT 'On Track',
    escalation_level INTEGER NOT NULL DEFAULT 0,
    delay_reason TEXT NOT NULL DEFAULT '',
    revised_resolution_at TEXT,
    last_evaluated_at TEXT NOT NULL DEFAULT (datetime('now')),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sla_escalations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sla_tracking_id INTEGER NOT NULL REFERENCES sla_tracking(id) ON DELETE CASCADE,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    incident_id INTEGER REFERENCES incidents(id) ON DELETE SET NULL,
    level INTEGER NOT NULL,
    notified_role TEXT NOT NULL,
    notified_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    reason TEXT NOT NULL,
    acknowledged INTEGER NOT NULL DEFAULT 0,
    acknowledged_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS officer_inspections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    incident_id INTEGER REFERENCES incidents(id) ON DELETE SET NULL,
    officer_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    client_mutation_id TEXT UNIQUE,
    base_updated_at TEXT NOT NULL DEFAULT '',
    gps_lat REAL,
    gps_lng REAL,
    remarks TEXT NOT NULL DEFAULT '',
    evidence_urls TEXT NOT NULL DEFAULT '[]',
    work_status TEXT NOT NULL DEFAULT '',
    sync_status TEXT NOT NULL DEFAULT 'synced',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


db = Database()
