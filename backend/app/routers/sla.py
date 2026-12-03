"""SLA Management, Policy Configuration, Escalation Queue, Delay Updates, and Compliance Analytics."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from ..database import db
from ..security import AUTHORITY_ROLES, check_jurisdiction_access, require_roles, sanitize_text
from ..services.realtime import tracking_hub
from ..services.sla_service import compute_business_deadline, ensure_sla_for_complaint, evaluate_all_slas
from ..services.tracking_service import create_notification_once, generate_tracking_id

router = APIRouter(prefix="/api/sla", tags=["sla"])


@router.get("/policies")
def list_sla_policies(user: dict = Depends(require_roles(*AUTHORITY_ROLES))):
    rows = db.query_all("SELECT * FROM sla_policies ORDER BY category, priority_level")
    for r in rows:
        for jf in ("working_days", "holidays"):
            if isinstance(r.get(jf), str):
                try:
                    r[jf] = json.loads(r[jf])
                except Exception:
                    r[jf] = []
    return rows


class SlaPolicyUpdate(BaseModel):
    category: str = Field(..., min_length=2, max_length=80)
    priority_level: str = Field(..., pattern="^(Critical|High|Medium|Low)$")
    response_target_hours: float = Field(..., gt=0, le=720)
    resolution_target_hours: float = Field(..., gt=0, le=2160)
    reminder_before_hours: float = Field(default=2.0, ge=0.25, le=72)
    working_days: list[str] = Field(default=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"])
    work_start_hour: int = Field(default=8, ge=0, le=23)
    work_end_hour: int = Field(default=20, ge=1, le=24)
    holidays: list[str] = Field(default=[])
    escalation_enabled: bool = True


@router.put("/policies")
def upsert_sla_policy(body: SlaPolicyUpdate, user: dict = Depends(require_roles("admin"))):
    if body.work_end_hour <= body.work_start_hour:
        raise HTTPException(status_code=400, detail="work_end_hour must be greater than work_start_hour.")
    now_iso = datetime.now(timezone.utc).isoformat()
    existing = db.query_one(
        "SELECT id FROM sla_policies WHERE category = ? AND priority_level = ?",
        (body.category, body.priority_level),
    )
    if existing:
        db.execute(
            """UPDATE sla_policies SET response_target_hours = ?, resolution_target_hours = ?,
               reminder_before_hours = ?, working_days = ?, work_start_hour = ?, work_end_hour = ?,
               holidays = ?, escalation_enabled = ?, updated_at = ? WHERE id = ?""",
            (
                body.response_target_hours,
                body.resolution_target_hours,
                body.reminder_before_hours,
                json.dumps(body.working_days),
                body.work_start_hour,
                body.work_end_hour,
                json.dumps(body.holidays),
                1 if body.escalation_enabled else 0,
                now_iso,
                existing["id"],
            ),
        )
        pid = existing["id"]
    else:
        pid = db.insert(
            """INSERT INTO sla_policies (category, priority_level, response_target_hours,
               resolution_target_hours, reminder_before_hours, working_days, work_start_hour,
               work_end_hour, holidays, escalation_enabled, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                sanitize_text(body.category, 80),
                body.priority_level,
                body.response_target_hours,
                body.resolution_target_hours,
                body.reminder_before_hours,
                json.dumps(body.working_days),
                body.work_start_hour,
                body.work_end_hour,
                json.dumps(body.holidays),
                1 if body.escalation_enabled else 0,
                now_iso,
            ),
        )
    db.insert(
        "INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details) VALUES (?, ?, ?, 'SLA Policy Updated', 'SlaPolicy', ?, ?)",
        (user["id"], user["name"], user["role"], pid, f"{body.category}/{body.priority_level}: resp={body.response_target_hours}h, res={body.resolution_target_hours}h"),
    )
    return db.query_one("SELECT * FROM sla_policies WHERE id = ?", (pid,))


@router.get("/monitor")
def sla_monitor(user: dict = Depends(require_roles(*AUTHORITY_ROLES))):
    evaluate_all_slas()
    rows = db.query_all(
        """SELECT s.*, c.tracking_id, c.title, c.category, c.priority_level, c.priority_score,
                  c.status AS complaint_status, c.ward, c.department_id, c.officer_name, c.created_at AS complaint_created_at,
                  d.name AS department_name
           FROM sla_tracking s
           JOIN complaints c ON c.id = s.complaint_id
           LEFT JOIN departments d ON d.id = c.department_id
           ORDER BY s.escalation_level DESC, s.resolution_due_at ASC"""
    )
    now = datetime.now(timezone.utc)
    items = []
    for r in rows:
        if not check_jurisdiction_access(user, r.get("ward"), r.get("department_id")):
            continue
        due_dt = datetime.fromisoformat(str(r.get("revised_resolution_at") or r["resolution_due_at"]).replace("Z", "+00:00"))
        if due_dt.tzinfo is None:
            due_dt = due_dt.replace(tzinfo=timezone.utc)
        created_dt = datetime.fromisoformat(str(r["complaint_created_at"]).replace("Z", "+00:00"))
        if created_dt.tzinfo is None:
            created_dt = created_dt.replace(tzinfo=timezone.utc)
        elapsed_h = round(max(0.0, (now - created_dt).total_seconds() / 3600.0), 1)
        remaining_h = round((due_dt - now).total_seconds() / 3600.0, 1)
        items.append({
            **r,
            "elapsed_hours": elapsed_h,
            "remaining_hours": remaining_h,
        })

    escalations = db.query_all(
        """SELECT e.*, c.tracking_id, c.title, c.ward, c.priority_level
           FROM sla_escalations e
           JOIN complaints c ON c.id = e.complaint_id
           ORDER BY e.acknowledged ASC, e.level DESC, e.id DESC LIMIT 60"""
    )
    return {
        "items": items,
        "escalations": [
            e for e in escalations if check_jurisdiction_access(user, e.get("ward"), None)
        ],
    }


class EvaluateSlaRequest(BaseModel):
    simulated_hours_ahead: float = Field(default=0.0, ge=0.0, le=720.0)


@router.post("/evaluate")
def trigger_sla_evaluation(
    body: EvaluateSlaRequest | None = None,
    user: dict = Depends(require_roles(*AUTHORITY_ROLES)),
):
    from datetime import timedelta

    now = datetime.now(timezone.utc)
    if body and body.simulated_hours_ahead > 0:
        now = now + timedelta(hours=body.simulated_hours_ahead)
    return evaluate_all_slas(now_override=now)


class DelayNoticeRequest(BaseModel):
    delay_reason: str = Field(..., min_length=5, max_length=600)
    revised_resolution_at: str = Field(..., min_length=8, max_length=64)


@router.post("/{complaint_id}/delay")
def record_sla_delay(
    complaint_id: int,
    body: DelayNoticeRequest,
    user: dict = Depends(require_roles(*AUTHORITY_ROLES)),
):
    comp = db.query_one("SELECT * FROM complaints WHERE id = ?", (complaint_id,))
    if not comp:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    if not check_jurisdiction_access(user, comp.get("ward"), comp.get("department_id")):
        raise HTTPException(status_code=403, detail="Outside your jurisdiction.")

    sla = ensure_sla_for_complaint(comp)
    reason = sanitize_text(body.delay_reason, 600)
    revised = sanitize_text(body.revised_resolution_at, 64)
    now_iso = datetime.now(timezone.utc).isoformat()

    if sla:
        db.execute(
            "UPDATE sla_tracking SET delay_reason = ?, revised_resolution_at = ?, last_evaluated_at = ? WHERE id = ?",
            (reason, revised, now_iso, sla["id"]),
        )
    db.execute(
        "UPDATE complaints SET expected_resolution_at = ?, last_public_update = ?, updated_at = ? WHERE id = ?",
        (revised, f"Revised ETA ({revised[:10]}): {reason}", now_iso, complaint_id),
    )
    db.insert(
        """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name,
           actor_role, note, is_public, event_type)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 'delay_notice')""",
        (complaint_id, comp.get("incident_id"), comp["status"], comp["status"], user["id"], user["name"], user["role"], f"Revised estimate {revised[:10]} — {reason}"),
    )

    tid = comp.get("tracking_id") or generate_tracking_id(complaint_id, comp.get("created_at"))
    if comp.get("citizen_email"):
        create_notification_once(
            user_id=comp.get("citizen_id"),
            user_email=comp["citizen_email"],
            title=f"{tid}: Revised Resolution Estimate",
            message=f"Delay reason: {reason}. Revised estimate: {revised[:10]}.",
            notif_type="delay",
            complaint_id=complaint_id,
            incident_id=comp.get("incident_id"),
            event_key=f"delay_{revised[:16]}",
        )
    tracking_hub.publish(
        event_type="complaint_updated",
        complaint_id=complaint_id,
        incident_id=comp.get("incident_id"),
        citizen_user_id=comp.get("citizen_id"),
        payload={"tracking_id": tid, "revised_resolution_at": revised, "delay_reason": reason},
    )
    return {"ok": True, "complaint_id": complaint_id, "revised_resolution_at": revised}


@router.post("/escalations/{esc_id}/ack")
def acknowledge_escalation(esc_id: int, user: dict = Depends(require_roles(*AUTHORITY_ROLES))):
    esc = db.query_one("SELECT * FROM sla_escalations WHERE id = ?", (esc_id,))
    if not esc:
        raise HTTPException(status_code=404, detail="Escalation not found.")
    db.execute(
        "UPDATE sla_escalations SET acknowledged = 1, acknowledged_by = ? WHERE id = ?",
        (user["id"], esc_id),
    )
    db.insert(
        "INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details) VALUES (?, ?, ?, 'Escalation Acknowledged', 'SlaEscalation', ?, ?)",
        (user["id"], user["name"], user["role"], esc_id, esc["reason"][:300]),
    )
    return {"ok": True, "escalation_id": esc_id}


@router.get("/analytics")
def sla_compliance_analytics(user: dict = Depends(require_roles(*AUTHORITY_ROLES))):
    evaluate_all_slas()
    rows = db.query_all(
        """SELECT s.sla_status, s.escalation_level, d.name AS dept_name, d.code AS dept_code, c.ward, c.department_id
           FROM sla_tracking s
           JOIN complaints c ON c.id = s.complaint_id
           LEFT JOIN departments d ON d.id = c.department_id"""
    )
    by_dept: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "on_track": 0, "due_soon": 0, "overdue": 0, "escalated": 0, "met": 0})
    summary = {"total": 0, "on_track": 0, "due_soon": 0, "overdue": 0, "escalated": 0, "met": 0}
    for r in rows:
        if not check_jurisdiction_access(user, r.get("ward"), r.get("department_id")):
            continue
        dkey = r.get("dept_code") or "UNASSIGNED"
        st = r["sla_status"]
        summary["total"] += 1
        by_dept[dkey]["total"] += 1
        k_map = {"On Track": "on_track", "Due Soon": "due_soon", "Overdue": "overdue", "Escalated": "escalated", "Met": "met"}
        bucket = k_map.get(st, "on_track")
        summary[bucket] += 1
        by_dept[dkey][bucket] += 1

    dept_list = []
    for code, counts in by_dept.items():
        compliant = counts["on_track"] + counts["due_soon"] + counts["met"]
        rate = round((compliant / max(1, counts["total"])) * 100, 1)
        dept_list.append({"department": code, **counts, "compliance_pct": rate})

    return {"summary": summary, "by_department": dept_list}
