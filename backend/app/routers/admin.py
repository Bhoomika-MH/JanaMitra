"""Admin console, Departments, Categories, Knowledge Base, Notifications, Feedback, and Backups."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from ..config import BACKUP_DIR, UPLOAD_DIR, settings
from ..database import db
from ..security import (
    ROLES,
    get_current_user,
    hash_password,
    require_roles,
    sanitize_text,
)
from ..services.ai_engine import embed_text

router = APIRouter(tags=["admin"])


# ---------------- Departments ----------------
@router.get("/api/departments")
def list_departments():
    return db.query_all("SELECT * FROM departments ORDER BY id")


class DeptPayload(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    code: str = Field(..., min_length=2, max_length=20)
    jurisdiction: str = Field(default="All Wards", max_length=120)
    officer_name: str = Field(default="", max_length=120)
    officer_count: int = Field(default=5, ge=1, le=500)
    sla_hours: int = Field(default=48, ge=1, le=720)
    email: str = Field(default="", max_length=160)


@router.post("/api/departments", status_code=status.HTTP_201_CREATED)
def create_department(body: DeptPayload, user: dict = Depends(require_roles("admin"))):
    did = db.insert(
        """INSERT INTO departments (name, code, jurisdiction, officer_name, officer_count, sla_hours, email)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            sanitize_text(body.name, 120),
            sanitize_text(body.code, 20).upper(),
            sanitize_text(body.jurisdiction, 120),
            sanitize_text(body.officer_name, 120),
            body.officer_count,
            body.sla_hours,
            sanitize_text(body.email, 160),
        ),
    )
    db.insert(
        "INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details) VALUES (?, ?, ?, 'Department Created', 'Department', ?, ?)",
        (user["id"], user["name"], user["role"], did, body.name),
    )
    return db.query_one("SELECT * FROM departments WHERE id = ?", (did,))


@router.put("/api/departments/{dept_id}")
def update_department(dept_id: int, body: DeptPayload, user: dict = Depends(require_roles("admin"))):
    db.execute(
        """UPDATE departments SET name = ?, code = ?, jurisdiction = ?, officer_name = ?,
           officer_count = ?, sla_hours = ?, email = ? WHERE id = ?""",
        (
            sanitize_text(body.name, 120),
            sanitize_text(body.code, 20).upper(),
            sanitize_text(body.jurisdiction, 120),
            sanitize_text(body.officer_name, 120),
            body.officer_count,
            body.sla_hours,
            sanitize_text(body.email, 160),
            dept_id,
        ),
    )
    return db.query_one("SELECT * FROM departments WHERE id = ?", (dept_id,))


@router.delete("/api/departments/{dept_id}")
def delete_department(dept_id: int, user: dict = Depends(require_roles("admin"))):
    db.execute("DELETE FROM departments WHERE id = ?", (dept_id,))
    db.insert(
        "INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details) VALUES (?, ?, ?, 'Department Deleted', 'Department', ?, ?)",
        (user["id"], user["name"], user["role"], dept_id, f"Deleted department #{dept_id}"),
    )
    return {"ok": True}


# ---------------- Categories ----------------
@router.get("/api/categories")
def list_categories():
    return db.query_all(
        """SELECT c.*, d.name AS department_name FROM categories c
           LEFT JOIN departments d ON d.id = c.department_id ORDER BY c.id"""
    )


class CatPayload(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    description: str = Field(default="", max_length=300)
    color: str = Field(default="#2563EB", max_length=20)
    department_id: int | None = None
    default_severity: str = Field(default="Medium", max_length=30)


@router.post("/api/categories", status_code=status.HTTP_201_CREATED)
def create_category(body: CatPayload, user: dict = Depends(require_roles("admin"))):
    slug = body.name.lower().strip().replace(" ", "-")
    cid = db.insert(
        """INSERT INTO categories (name, slug, description, color, department_id, default_severity)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            sanitize_text(body.name, 80),
            slug,
            sanitize_text(body.description, 300),
            sanitize_text(body.color, 20),
            body.department_id,
            body.default_severity,
        ),
    )
    return db.query_one("SELECT * FROM categories WHERE id = ?", (cid,))


@router.delete("/api/categories/{cat_id}")
def delete_category(cat_id: int, user: dict = Depends(require_roles("admin"))):
    db.execute("DELETE FROM categories WHERE id = ?", (cat_id,))
    return {"ok": True}


# ---------------- Knowledge Base ----------------
@router.get("/api/knowledge")
def list_knowledge(user: dict = Depends(require_roles("officer", "supervisor", "admin"))):
    rows = db.query_all("SELECT id, title, category, content, source, tags, created_at FROM knowledge_base ORDER BY id DESC")
    return rows


class KbPayload(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    category: str = Field(default="Policy", max_length=80)
    content: str = Field(..., min_length=10, max_length=8000)
    source: str = Field(..., min_length=2, max_length=200)
    tags: str = Field(default="", max_length=300)


@router.post("/api/knowledge", status_code=status.HTTP_201_CREATED)
def create_knowledge(body: KbPayload, user: dict = Depends(require_roles("admin"))):
    text_for_emb = f"{body.title} {body.content} {body.tags}"
    emb = json.dumps(embed_text(text_for_emb))
    kid = db.insert(
        """INSERT INTO knowledge_base (title, category, content, source, tags, embedding, created_by)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            sanitize_text(body.title, 200),
            sanitize_text(body.category, 80),
            sanitize_text(body.content, 8000),
            sanitize_text(body.source, 200),
            sanitize_text(body.tags, 300),
            emb,
            user["id"],
        ),
    )
    db.insert(
        "INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details) VALUES (?, ?, ?, 'KB Document Added', 'KnowledgeBase', ?, ?)",
        (user["id"], user["name"], user["role"], kid, body.title),
    )
    return db.query_one("SELECT id, title, category, content, source, tags, created_at FROM knowledge_base WHERE id = ?", (kid,))


@router.delete("/api/knowledge/{kb_id}")
def delete_knowledge(kb_id: int, user: dict = Depends(require_roles("admin"))):
    db.execute("DELETE FROM knowledge_base WHERE id = ?", (kb_id,))
    return {"ok": True}


# ---------------- Notifications ----------------
@router.get("/api/notifications")
def list_notifications(user: dict = Depends(get_current_user)):
    return db.query_all(
        """SELECT * FROM notifications
           WHERE user_id = ? OR LOWER(user_email) = LOWER(?)
           ORDER BY id DESC LIMIT 40""",
        (user["id"], user["email"]),
    )


@router.put("/api/notifications/{notif_id}/read")
def mark_notification_read(notif_id: int, user: dict = Depends(get_current_user)):
    n = db.query_one("SELECT * FROM notifications WHERE id = ?", (notif_id,))
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found.")
    if n.get("user_id") != user["id"] and n.get("user_email", "").lower() != user["email"].lower():
        raise HTTPException(status_code=403, detail="Cannot modify another user's notification.")
    db.execute("UPDATE notifications SET is_read = 1 WHERE id = ?", (notif_id,))
    return {"ok": True}


# ---------------- Feedback & Reopen ----------------
@router.get("/api/feedback")
def list_feedback(user: dict = Depends(get_current_user)):
    if user["role"] == "citizen":
        return db.query_all("SELECT * FROM feedback WHERE citizen_id = ? ORDER BY id DESC", (user["id"],))
    return db.query_all("SELECT * FROM feedback ORDER BY id DESC LIMIT 50")


class FeedbackPayload(BaseModel):
    complaint_id: int
    rating: int = Field(default=5, ge=1, le=5)
    comment: str = Field(default="", max_length=1000)
    verified: bool = True
    reopen_reason: str = Field(default="", max_length=500)


@router.post("/api/feedback", status_code=status.HTTP_201_CREATED)
def submit_feedback(body: FeedbackPayload, user: dict = Depends(get_current_user)):
    comp = db.query_one("SELECT * FROM complaints WHERE id = ?", (body.complaint_id,))
    if not comp:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    if user["role"] == "citizen" and comp.get("citizen_id") != user["id"] and comp.get("citizen_email") != user["email"]:
        raise HTTPException(status_code=403, detail="You can only submit feedback for your own complaints.")

    fid = db.insert(
        """INSERT INTO feedback (complaint_id, citizen_id, citizen_email, rating, comment, verified, reopen_reason)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            body.complaint_id,
            user["id"],
            user["email"],
            body.rating,
            sanitize_text(body.comment, 1000),
            1 if body.verified else 0,
            sanitize_text(body.reopen_reason, 500),
        ),
    )

    now_iso = datetime.now(timezone.utc).isoformat()
    if body.verified:
        # Citizen confirmation updates human_verified on latest evidence if present
        db.execute(
            "UPDATE resolution_evidence SET human_verified = 1, verified_by = ?, verification_note = ?, verified_at = ? WHERE complaint_id = ?",
            (user["id"], sanitize_text(body.comment or "Verified by citizen", 400), now_iso, body.complaint_id),
        )
    else:
        db.execute("UPDATE complaints SET status = 'Reopened', updated_at = ? WHERE id = ?", (now_iso, body.complaint_id))
        db.insert(
            """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name, actor_role, note)
               VALUES (?, ?, ?, 'Reopened', ?, ?, ?, ?)""",
            (
                body.complaint_id,
                comp.get("incident_id"),
                comp["status"],
                user["id"],
                user["name"],
                user["role"],
                sanitize_text(body.reopen_reason or body.comment or "Citizen reopened complaint", 500),
            ),
        )
        db.insert(
            "INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details) VALUES (?, ?, ?, 'Complaint Reopened', 'Complaint', ?, ?)",
            (user["id"], user["name"], user["role"], body.complaint_id, sanitize_text(body.reopen_reason or body.comment, 300)),
        )

    return db.query_one("SELECT * FROM feedback WHERE id = ?", (fid,))


# ---------------- Admin Overview, Users, Config, Backups ----------------
@router.get("/api/admin")
def admin_overview(request: Request, user: dict = Depends(require_roles("admin"))):
    audit = db.query_all("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 80")
    ai_logs = db.query_all("SELECT * FROM ai_decision_logs ORDER BY id DESC LIMIT 80")
    config = db.query_all("SELECT * FROM app_config ORDER BY id")
    users = db.query_all(
        "SELECT id, name, email, role, ward, department_id, phone, is_active, created_at FROM users ORDER BY id"
    )
    feedback = db.query_all("SELECT * FROM feedback ORDER BY id DESC LIMIT 40")

    upload_bytes = sum(f.stat().st_size for f in UPLOAD_DIR.glob("*") if f.is_file())
    backups = sorted(
        [{"name": b.name, "size_kb": round(b.stat().st_size / 1024, 1)} for b in BACKUP_DIR.glob("*.json")],
        key=lambda x: x["name"],
        reverse=True,
    )
    metrics = getattr(request.app.state, "metrics", {"requests": 0, "errors": 0, "avg_latency_ms": 0.0})
    db_version = ""
    extensions: list[str] = []
    if db.use_postgres:
        ver_row = db.query_one("SELECT version() AS v")
        db_version = str((ver_row or {}).get("v") or "").split(" on ")[0]
        ext_rows = db.query_all("SELECT extname FROM pg_extension ORDER BY extname")
        extensions = [str(r["extname"]) for r in ext_rows]
    else:
        ver_row = db.query_one("SELECT sqlite_version() AS v")
        db_version = f"SQLite {(ver_row or {}).get('v') or ''}".strip()

    comp_cnt = (db.query_one("SELECT COUNT(*) AS c FROM complaints") or {}).get("c", 0)
    inc_cnt = (db.query_one("SELECT COUNT(*) AS c FROM incidents") or {}).get("c", 0)
    notif_cnt = (db.query_one("SELECT COUNT(*) AS c FROM notifications") or {}).get("c", 0)

    return {
        "audit": audit,
        "aiLogs": ai_logs,
        "config": config,
        "profiles": users,
        "feedback": feedback,
        "systemHealth": {
            "status": "operational",
            "dbEngine": "PostgreSQL + PostGIS + pgvector" if db.use_postgres else "SQLite (PostGIS/pgvector schema ready)",
            "dbVersion": db_version,
            "extensions": extensions,
            "tableCounts": {"complaints": comp_cnt, "incidents": inc_cnt, "notifications": notif_cnt},
            "totalRequests": metrics.get("requests", 0),
            "errorCount": metrics.get("errors", 0),
            "avgLatencyMs": round(metrics.get("avg_latency_ms", 0.0), 2),
            "slowQueryCount": len(getattr(db, "slow_queries", [])),
            "env": settings.ENV,
            "uploadStorageKb": round(upload_bytes / 1024, 1),
            "backups": backups[:5],
        },
    }


class ConfigUpdate(BaseModel):
    key: str
    value: str


@router.put("/api/admin")
def update_config(body: ConfigUpdate, user: dict = Depends(require_roles("admin"))):
    existing = db.query_one("SELECT * FROM app_config WHERE key = ?", (body.key,))
    if not existing:
        raise HTTPException(status_code=404, detail="Configuration key not found.")
    now_iso = datetime.now(timezone.utc).isoformat()
    db.execute(
        "UPDATE app_config SET value = ?, updated_at = ? WHERE key = ?",
        (sanitize_text(body.value, 300), now_iso, body.key),
    )
    db.insert(
        "INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, details) VALUES (?, ?, ?, 'Config Updated', ?, ?)",
        (user["id"], user["name"], user["role"], body.key, f"Updated {body.key} = {body.value}"),
    )
    return db.query_one("SELECT * FROM app_config WHERE key = ?", (body.key,))


class AdminUserCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=4, max_length=160)
    password: str = Field(default="password123", min_length=6, max_length=128)
    role: str = Field(..., pattern="^(citizen|officer|supervisor|admin)$")
    ward: str = Field(default="All Wards", max_length=120)
    department_id: int | None = None
    phone: str = Field(default="", max_length=30)


@router.post("/api/admin/users", status_code=status.HTTP_201_CREATED)
def admin_create_user(body: AdminUserCreate, user: dict = Depends(require_roles("admin"))):
    email = body.email.strip().lower()
    if db.query_one("SELECT id FROM users WHERE LOWER(email) = ?", (email,)):
        raise HTTPException(status_code=400, detail="Email already registered.")
    uid = db.insert(
        """INSERT INTO users (name, email, password_hash, role, ward, department_id, phone)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            sanitize_text(body.name, 120),
            email,
            hash_password(body.password),
            body.role,
            sanitize_text(body.ward, 120),
            body.department_id,
            sanitize_text(body.phone, 30),
        ),
    )
    db.insert(
        "INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details) VALUES (?, ?, ?, 'User Created', 'User', ?, ?)",
        (user["id"], user["name"], user["role"], uid, f"{email} ({body.role})"),
    )
    return db.query_one("SELECT id, name, email, role, ward, department_id, phone, is_active, created_at FROM users WHERE id = ?", (uid,))


class AdminUserUpdate(BaseModel):
    role: str | None = Field(default=None, pattern="^(citizen|officer|supervisor|admin)$")
    ward: str | None = Field(default=None, max_length=120)
    department_id: int | None = None
    is_active: bool | None = None


@router.put("/api/admin/users/{target_id}")
def admin_update_user(target_id: int, body: AdminUserUpdate, user: dict = Depends(require_roles("admin"))):
    target = db.query_one("SELECT * FROM users WHERE id = ?", (target_id,))
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    updates: dict[str, Any] = {"updated_at": datetime.now(timezone.utc).isoformat()}
    if body.role is not None:
        updates["role"] = body.role
    if body.ward is not None:
        updates["ward"] = sanitize_text(body.ward, 120)
    if body.department_id is not None:
        updates["department_id"] = body.department_id
    if body.is_active is not None:
        updates["is_active"] = 1 if body.is_active else 0

    set_clause = ", ".join(f"{k} = ?" for k in updates)
    db.execute(f"UPDATE users SET {set_clause} WHERE id = ?", (*updates.values(), target_id))
    db.insert(
        "INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details) VALUES (?, ?, ?, 'User Updated', 'User', ?, ?)",
        (user["id"], user["name"], user["role"], target_id, json.dumps(updates)),
    )
    return db.query_one("SELECT id, name, email, role, ward, department_id, phone, is_active, created_at FROM users WHERE id = ?", (target_id,))


@router.post("/api/admin/backup")
def create_backup(user: dict = Depends(require_roles("admin"))):
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    snapshot = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "created_by": user["email"],
        "tables": {
            "departments": db.query_all("SELECT * FROM departments"),
            "categories": db.query_all("SELECT * FROM categories"),
            "complaints": db.query_all("SELECT * FROM complaints"),
            "incidents": db.query_all("SELECT * FROM incidents"),
            "incident_merge_reviews": db.query_all("SELECT * FROM incident_merge_reviews"),
            "knowledge_base": db.query_all("SELECT id, title, category, content, source, tags, created_at FROM knowledge_base"),
            "app_config": db.query_all("SELECT * FROM app_config"),
            "audit_logs": db.query_all("SELECT * FROM audit_logs"),
        },
    }
    raw = json.dumps(snapshot, indent=2).encode("utf-8")
    sha = hashlib.sha256(raw).hexdigest()
    fname = f"civicsense_backup_{ts}.json"
    (BACKUP_DIR / fname).write_bytes(raw)
    db.insert(
        "INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, details) VALUES (?, ?, ?, 'Database Backup Created', 'System', ?)",
        (user["id"], user["name"], user["role"], f"{fname} (sha256={sha[:16]}...)"),
    )
    return {"filename": fname, "size_kb": round(len(raw) / 1024, 1), "sha256": sha}


@router.post("/api/admin/demo-reset")
def reset_demo_dataset_endpoint(user: dict = Depends(require_roles("admin"))):
    """Safely resets synthetic demo rows (is_demo = 1) outside production; preserves all live records."""
    if settings.ENV == "production":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo reset is disabled in production environments.",
        )
    summary = db.reset_demo_dataset()
    from ..services.sla_service import ensure_sla_for_complaint, evaluate_all_slas

    for comp in db.query_all("SELECT * FROM complaints WHERE is_demo = 1"):
        ensure_sla_for_complaint(comp)
    evaluate_all_slas()
    db.insert(
        "INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, details) VALUES (?, ?, ?, 'Demo Dataset Reset', 'System', ?)",
        (user["id"], user["name"], user["role"], json.dumps(summary)),
    )
    return {"ok": True, **summary}
