"""Real-time Complaint Tracking domain service: lifecycle transitions, 8-stage visual timeline,
privacy-safe public history, consolidated incident projection, and deduplicated notifications.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from ..database import db
from .realtime import tracking_hub

STATUS_ALIASES: dict[str, str] = {
    "submitted": "Submitted",
    "ai_processed": "AI Processed",
    "ai processed": "AI Processed",
    "under_review": "Under Review",
    "under review": "Under Review",
    "department_assigned": "Department Assigned",
    "department assigned": "Department Assigned",
    "officer_assigned": "Officer Assigned",
    "officer assigned": "Officer Assigned",
    "assigned": "Assigned",
    "in_progress": "In Progress",
    "in progress": "In Progress",
    "resolved": "Resolved",
    "resolution_submitted": "Resolved",
    "verified": "Verified",
    "resolution_verified": "Verified",
    "needs_information": "Needs Information",
    "needs information": "Needs Information",
    "rejected": "Rejected",
    "reopened": "Reopened",
    "cancelled": "Cancelled",
}

EXCEPTIONAL_STATUSES = {"Needs Information", "Rejected", "Reopened", "Cancelled"}

# Valid status transition graph
VALID_TRANSITIONS: dict[str, set[str]] = {
    "Submitted": {
        "AI Processed", "Under Review", "Department Assigned", "Officer Assigned",
        "Assigned", "In Progress", "Resolved", "Needs Information", "Rejected", "Cancelled",
    },
    "AI Processed": {
        "Under Review", "Department Assigned", "Officer Assigned", "Assigned",
        "In Progress", "Resolved", "Needs Information", "Rejected", "Cancelled",
    },
    "Under Review": {
        "Department Assigned", "Officer Assigned", "Assigned", "In Progress",
        "Needs Information", "Rejected", "Cancelled", "Resolved",
    },
    "Department Assigned": {
        "Officer Assigned", "Assigned", "In Progress", "Needs Information",
        "Rejected", "Resolved", "Cancelled",
    },
    "Officer Assigned": {
        "In Progress", "Needs Information", "Rejected", "Resolved", "Cancelled",
    },
    "Assigned": {
        "Officer Assigned", "In Progress", "Needs Information", "Rejected",
        "Resolved", "Cancelled",
    },
    "Needs Information": {
        "Under Review", "Department Assigned", "Officer Assigned", "Assigned",
        "In Progress", "Rejected", "Cancelled",
    },
    "In Progress": {
        "Needs Information", "Resolved", "Rejected",
    },
    "Resolved": {
        "Verified", "Reopened", "In Progress",
    },
    "Reopened": {
        "Under Review", "Department Assigned", "Officer Assigned", "Assigned",
        "In Progress", "Needs Information", "Resolved", "Rejected",
    },
    "Verified": set(),
    "Rejected": set(),
    "Cancelled": set(),
}

STAGE_ORDER = [
    ("Submitted", "Complaint Submitted"),
    ("AI Processed", "AI Processing Completed"),
    ("Under Review", "Under Authority Review"),
    ("Department Assigned", "Department Assigned"),
    ("Officer Assigned", "Officer Assigned"),
    ("In Progress", "Work In Progress"),
    ("Resolved", "Resolution Submitted"),
    ("Verified", "Resolution Verified"),
]

STATUS_STAGE_INDEX = {
    "Submitted": 0,
    "AI Processed": 1,
    "Under Review": 2,
    "Department Assigned": 3,
    "Officer Assigned": 4,
    "Assigned": 4,
    "In Progress": 5,
    "Resolved": 6,
    "Verified": 7,
}


def normalize_status(raw: str | None) -> str:
    if not raw:
        return "Submitted"
    key = raw.strip().lower().replace("-", "_")
    return STATUS_ALIASES.get(key, raw.strip())


def validate_transition(current_status: str, new_status: str) -> tuple[bool, str]:
    cur = normalize_status(current_status)
    nxt = normalize_status(new_status)
    if cur == nxt:
        return True, ""
    allowed = VALID_TRANSITIONS.get(cur, set())
    if nxt not in allowed:
        return False, f"Invalid status transition from '{cur}' to '{nxt}'."
    return True, ""


def generate_tracking_id(complaint_id: int, created_at: str | None = None) -> str:
    yr = str(created_at or datetime.now(timezone.utc).year)[:4]
    if not yr.isdigit():
        yr = str(datetime.now(timezone.utc).year)
    return f"CS-{yr}-{complaint_id:06d}"


def create_notification_once(
    *,
    user_id: int | None,
    user_email: str,
    title: str,
    message: str,
    notif_type: str,
    complaint_id: int | None = None,
    incident_id: int | None = None,
    event_key: str = "",
) -> int | None:
    """Create notification if an identical event_key hasn't already been sent to this user for this complaint."""
    if not user_id and not user_email:
        return None
    if event_key and complaint_id is not None:
        existing = db.query_one(
            """SELECT id FROM notifications
               WHERE complaint_id = ? AND event_key = ? AND (user_id = ? OR LOWER(user_email) = LOWER(?))""",
            (complaint_id, event_key, user_id or -1, user_email or ""),
        )
        if existing:
            return None

    nid = db.insert(
        """INSERT INTO notifications (user_id, user_email, title, message, type, complaint_id, incident_id, event_key)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (user_id, user_email, title, message, notif_type, complaint_id, incident_id, event_key),
    )
    tracking_hub.publish(
        event_type="notification_created",
        complaint_id=complaint_id,
        incident_id=incident_id,
        citizen_user_id=user_id,
        payload={"notification_id": nid, "title": title, "message": message, "type": notif_type},
    )
    return nid


def _role_display(role: str, dept_name: str) -> str:
    if role == "citizen":
        return "Reporting Citizen"
    if role == "system":
        return "CivicSense AI Engine"
    if role == "supervisor":
        return f"Supervisor{f' — {dept_name}' if dept_name else ''}"
    if role == "admin":
        return "Platform Administrator"
    return f"Department Officer{f' — {dept_name}' if dept_name else ''}"


def get_public_action_history(complaint_id: int, incident_id: int | None = None) -> list[dict[str, Any]]:
    """Return chronological public action history without exposing internal notes or private officer PII."""
    rows = db.query_all(
        """SELECT id, complaint_id, incident_id, from_status, to_status, actor_role,
                  department_name, note, event_type, evidence_url, created_at
           FROM status_history
           WHERE complaint_id = ? AND is_public = 1
           ORDER BY id ASC""",
        (complaint_id,),
    )
    entries: list[dict[str, Any]] = []
    for r in rows:
        entries.append({
            "id": f"c-{r['id']}",
            "source": "complaint",
            "event_type": r.get("event_type") or "status_change",
            "from_status": r.get("from_status") or "",
            "status": r["to_status"],
            "remarks": r.get("note") or f"Status updated to {r['to_status']}",
            "responsible_actor": _role_display(r.get("actor_role", "officer"), r.get("department_name", "")),
            "department": r.get("department_name") or "",
            "evidence_url": r.get("evidence_url") or "",
            "timestamp": r["created_at"],
        })

    if incident_id:
        inc_rows = db.query_all(
            """SELECT id, incident_id, from_status, to_status, actor_role, department_name, note, created_at
               FROM incident_status_history
               WHERE incident_id = ? AND is_public = 1
               ORDER BY id ASC""",
            (incident_id,),
        )
        for ir in inc_rows:
            entries.append({
                "id": f"i-{ir['id']}",
                "source": "incident_cluster",
                "event_type": "incident_update",
                "from_status": ir.get("from_status") or "",
                "status": ir["to_status"],
                "remarks": ir.get("note") or f"Consolidated incident updated to {ir['to_status']}",
                "responsible_actor": _role_display(ir.get("actor_role", "officer"), ir.get("department_name", "")),
                "department": ir.get("department_name") or "",
                "evidence_url": "",
                "timestamp": ir["created_at"],
            })

    entries.sort(key=lambda x: str(x["timestamp"]))
    return entries


def build_visual_timeline(
    complaint: dict[str, Any],
    history_rows: list[dict[str, Any]],
    evidence_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute the 8-stage visual tracking timeline + any exceptional status indicator."""
    cur_status = normalize_status(complaint.get("status"))
    is_exceptional = cur_status in EXCEPTIONAL_STATUSES

    # Collect timestamps observed per stage
    ts_by_stage: dict[str, str] = {
        "Submitted": complaint.get("created_at") or "",
        "AI Processed": complaint.get("ai_processed_at") or complaint.get("created_at") or "",
        "Under Review": "",
        "Department Assigned": complaint.get("dept_assigned_at") or "",
        "Officer Assigned": complaint.get("officer_assigned_at") or "",
        "In Progress": complaint.get("work_started_at") or "",
        "Resolved": complaint.get("resolution_submitted_at") or complaint.get("resolved_at") or "",
        "Verified": complaint.get("verified_at") or "",
    }

    for h in history_rows:
        st = normalize_status(h.get("to_status"))
        ev = h.get("event_type", "")
        if st == "Assigned" and not ts_by_stage["Officer Assigned"]:
            ts_by_stage["Officer Assigned"] = h["created_at"]
        if ev == "dept_assigned" and not ts_by_stage["Department Assigned"]:
            ts_by_stage["Department Assigned"] = h["created_at"]
        if ev == "officer_assigned" and not ts_by_stage["Officer Assigned"]:
            ts_by_stage["Officer Assigned"] = h["created_at"]
        if st in ts_by_stage and not ts_by_stage[st]:
            ts_by_stage[st] = h["created_at"]

    if complaint.get("department_id") and not ts_by_stage["Department Assigned"]:
        ts_by_stage["Department Assigned"] = complaint.get("ai_processed_at") or complaint.get("created_at") or ""

    if any(ev.get("human_verified") for ev in evidence_rows) and not ts_by_stage["Verified"]:
        verified_ev = next((ev for ev in evidence_rows if ev.get("human_verified")), None)
        if verified_ev:
            ts_by_stage["Verified"] = verified_ev.get("verified_at") or ""

    # Determine active linear stage index
    if cur_status in STATUS_STAGE_INDEX:
        active_idx = STATUS_STAGE_INDEX[cur_status]
    elif cur_status == "Reopened":
        active_idx = 2  # Returns to authority review/work cycle
    elif cur_status == "Needs Information":
        active_idx = 2
    else:
        # Rejected / Cancelled
        active_idx = max(
            (i for i, (code, _) in enumerate(STAGE_ORDER) if ts_by_stage.get(code)),
            default=0,
        )

    stages = []
    for idx, (code, label) in enumerate(STAGE_ORDER):
        ts = ts_by_stage.get(code, "")
        if cur_status == "Verified":
            state = "completed"
        elif idx < active_idx:
            state = "completed"
        elif idx == active_idx and not is_exceptional:
            state = "current"
        elif ts and idx <= active_idx:
            state = "completed"
        else:
            state = "pending"

        stages.append({
            "step": idx + 1,
            "key": code,
            "label": label,
            "state": state,
            "timestamp": ts or None,
        })

    return {
        "current_status": cur_status,
        "is_exceptional": is_exceptional,
        "exceptional_status": cur_status if is_exceptional else None,
        "stages": stages,
    }


def build_tracking_detail(complaint_row: dict[str, Any], viewer_role: str) -> dict[str, Any]:
    """Build complete tracking view for a complaint, redacting internal notes & private PII for citizens."""
    cid = int(complaint_row["id"])
    inc_id = complaint_row.get("incident_id")

    history_rows = db.query_all(
        "SELECT * FROM status_history WHERE complaint_id = ? ORDER BY id ASC",
        (cid,),
    )
    evidence_rows = db.query_all(
        "SELECT * FROM resolution_evidence WHERE complaint_id = ? ORDER BY id DESC",
        (cid,),
    )
    feedback_rows = db.query_all(
        "SELECT id, complaint_id, rating, comment, verified, reopen_reason, evidence_url, created_at FROM feedback WHERE complaint_id = ? ORDER BY id DESC",
        (cid,),
    )
    notif_rows = db.query_all(
        "SELECT id, title, message, type, complaint_id, incident_id, is_read, created_at FROM notifications WHERE complaint_id = ? ORDER BY id DESC",
        (cid,),
    )

    timeline = build_visual_timeline(complaint_row, history_rows, evidence_rows)
    public_history = get_public_action_history(cid, inc_id)

    # Consolidated incident public summary (NO other citizens' PII exposed!)
    incident_summary = None
    if inc_id:
        inc = db.query_one(
            """SELECT i.id, i.title, i.summary, i.category, i.status, i.priority_level, i.priority_score,
                      i.ward, i.complaint_count, i.first_report, i.latest_report, d.name AS department_name
               FROM incidents i LEFT JOIN departments d ON d.id = i.department_id
               WHERE i.id = ?""",
            (inc_id,),
        )
        if inc:
            inc_hist = db.query_all(
                """SELECT id, from_status, to_status, actor_role, department_name, note, created_at
                   FROM incident_status_history WHERE incident_id = ? AND is_public = 1 ORDER BY id ASC""",
                (inc_id,),
            )
            incident_summary = {
                **inc,
                "public_history": inc_hist,
            }

    progress_photos = []
    if isinstance(complaint_row.get("progress_photos"), str):
        try:
            progress_photos = json.loads(complaint_row["progress_photos"])
        except Exception:
            progress_photos = []
    elif isinstance(complaint_row.get("progress_photos"), list):
        progress_photos = complaint_row["progress_photos"]

    priority_factors = {}
    if isinstance(complaint_row.get("priority_factors"), str):
        try:
            priority_factors = json.loads(complaint_row["priority_factors"])
        except Exception:
            priority_factors = {}

    # Sanitize private fields for citizen viewers
    is_authority = viewer_role in ("officer", "supervisor", "admin")
    assigned_role_label = (
        f"Assigned Field Team ({complaint_row.get('department_name') or 'Civic Dept'})"
        if not is_authority
        else (complaint_row.get("officer_name") or "Unassigned")
    )

    complaint_info = {
        "id": cid,
        "tracking_id": complaint_row.get("tracking_id") or generate_tracking_id(cid, complaint_row.get("created_at")),
        "title": complaint_row["title"],
        "description": complaint_row["description"],
        "original_language": complaint_row.get("original_language", "English"),
        "translated_text": complaint_row.get("translated_text", ""),
        "audio_transcript": complaint_row.get("audio_transcript", ""),
        "category": complaint_row["category"],
        "severity": complaint_row.get("severity", "Medium"),
        "status": normalize_status(complaint_row.get("status")),
        "priority_score": complaint_row.get("priority_score", 50),
        "priority_level": complaint_row.get("priority_level", "Medium"),
        "priority_factors": priority_factors,
        "lat": complaint_row["lat"],
        "lng": complaint_row["lng"],
        "address": complaint_row.get("address", ""),
        "ward": complaint_row.get("ward", ""),
        "city": complaint_row.get("city", "Bengaluru"),
        "department_name": complaint_row.get("department_name") or "Pending Assignment",
        "assigned_handler": assigned_role_label,
        "ai_summary": complaint_row.get("ai_summary", ""),
        "ai_confidence": complaint_row.get("ai_confidence", 0.8),
        "image_url": complaint_row.get("image_url", ""),
        "progress_photos": progress_photos,
        "resolution_notes": complaint_row.get("resolution_notes", ""),
        "expected_resolution_at": complaint_row.get("expected_resolution_at") or None,
        "reopen_count": int(complaint_row.get("reopen_count") or 0),
        "incident_id": inc_id,
        "created_at": complaint_row["created_at"],
        "updated_at": complaint_row.get("updated_at") or complaint_row["created_at"],
        "resolved_at": complaint_row.get("resolved_at"),
        "verified_at": complaint_row.get("verified_at"),
    }
    if is_authority:
        complaint_info["internal_notes"] = complaint_row.get("internal_notes", "")
        complaint_info["officer_name"] = complaint_row.get("officer_name", "")

    return {
        "complaint": complaint_info,
        "timeline": timeline,
        "public_history": public_history,
        "incident_summary": incident_summary,
        "resolution_evidence": evidence_rows,
        "feedback": feedback_rows,
        "notifications": notif_rows,
    }
