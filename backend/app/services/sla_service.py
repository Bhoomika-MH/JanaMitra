"""SLA Management, Business-Calendar Deadline Calculation, and Automatic 3-Level Escalation Engine."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from ..database import db
from .realtime import tracking_hub
from .tracking_service import create_notification_once, generate_tracking_id, normalize_status

WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _parse_dt(val: str | None) -> datetime:
    if not val:
        return datetime.now(timezone.utc)
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return datetime.now(timezone.utc)


def compute_business_deadline(
    start_dt: datetime,
    target_hours: float,
    working_days: list[str] | None = None,
    work_start_hour: int = 8,
    work_end_hour: int = 20,
    holidays: list[str] | None = None,
) -> datetime:
    """Compute SLA deadline advancing only during configured working days, hours, and non-holidays."""
    if target_hours <= 0:
        return start_dt

    allowed_days = set(working_days or ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"])
    holiday_set = set(holidays or [])
    daily_span = max(1, work_end_hour - work_start_hour)

    # For very short emergency response targets (<4h) or 24h continuous critical SLAs,
    # if work_start_hour == 0 and work_end_hour == 24, advance wall clock directly.
    if len(allowed_days) == 7 and work_start_hour == 0 and work_end_hour == 24 and not holiday_set:
        return start_dt + timedelta(hours=target_hours)

    remaining_minutes = int(round(target_hours * 60))
    cursor = start_dt.astimezone(timezone.utc)

    # Safety bound: max 90 calendar days search
    for _ in range(90 * 24 * 4):
        if remaining_minutes <= 0:
            break
        day_name = WEEKDAY_NAMES[cursor.weekday()]
        date_str = cursor.strftime("%Y-%m-%d")
        in_workday = day_name in allowed_days and date_str not in holiday_set
        if not in_workday:
            next_day = (cursor + timedelta(days=1)).replace(hour=work_start_hour, minute=0, second=0, microsecond=0)
            cursor = next_day
            continue

        if cursor.hour < work_start_hour:
            cursor = cursor.replace(hour=work_start_hour, minute=0, second=0, microsecond=0)
        elif cursor.hour >= work_end_hour:
            cursor = (cursor + timedelta(days=1)).replace(hour=work_start_hour, minute=0, second=0, microsecond=0)
            continue

        day_end = cursor.replace(hour=work_end_hour, minute=0, second=0, microsecond=0)
        avail_min = int((day_end - cursor).total_seconds() // 60)
        if avail_min <= 0:
            cursor = (cursor + timedelta(days=1)).replace(hour=work_start_hour, minute=0, second=0, microsecond=0)
            continue

        consume = min(remaining_minutes, avail_min)
        cursor = cursor + timedelta(minutes=consume)
        remaining_minutes -= consume
        if remaining_minutes > 0 and cursor >= day_end:
            cursor = (cursor + timedelta(days=1)).replace(hour=work_start_hour, minute=0, second=0, microsecond=0)

    # Ensure if daily_span was small we return UTC ISO
    _ = daily_span
    return cursor


def get_policy_for(category: str, priority_level: str) -> dict[str, Any] | None:
    pol = db.query_one(
        "SELECT * FROM sla_policies WHERE category = ? AND priority_level = ?",
        (category, priority_level),
    )
    if not pol:
        pol = db.query_one(
            "SELECT * FROM sla_policies WHERE category = 'Default' AND priority_level = ?",
            (priority_level,),
        )
    if not pol:
        pol = db.query_one("SELECT * FROM sla_policies ORDER BY id LIMIT 1")
    if pol:
        for jf in ("working_days", "holidays"):
            if isinstance(pol.get(jf), str):
                try:
                    pol[jf] = json.loads(pol[jf])
                except Exception:
                    pol[jf] = []
    return pol


def ensure_sla_for_complaint(complaint: dict[str, Any]) -> dict[str, Any] | None:
    existing = db.query_one("SELECT * FROM sla_tracking WHERE complaint_id = ?", (complaint["id"],))
    if existing:
        return existing

    pol = get_policy_for(complaint.get("category", "Default"), complaint.get("priority_level", "Medium"))
    if not pol:
        return None

    created_dt = _parse_dt(complaint.get("created_at"))
    resp_due = compute_business_deadline(
        created_dt,
        float(pol["response_target_hours"]),
        pol.get("working_days"),
        int(pol.get("work_start_hour", 8)),
        int(pol.get("work_end_hour", 20)),
        pol.get("holidays"),
    )
    res_due = compute_business_deadline(
        created_dt,
        float(pol["resolution_target_hours"]),
        pol.get("working_days"),
        int(pol.get("work_start_hour", 8)),
        int(pol.get("work_end_hour", 20)),
        pol.get("holidays"),
    )
    status_norm = normalize_status(complaint.get("status"))
    is_done = status_norm in ("Resolved", "Verified")
    sla_status = "Met" if is_done else "On Track"

    sid = db.insert(
        """INSERT INTO sla_tracking (complaint_id, incident_id, policy_id, response_due_at, resolution_due_at,
           responded_at, resolved_at, sla_status, escalation_level, last_evaluated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)""",
        (
            complaint["id"],
            complaint.get("incident_id"),
            pol["id"],
            resp_due.isoformat(),
            res_due.isoformat(),
            complaint.get("officer_assigned_at") or complaint.get("work_started_at"),
            complaint.get("resolved_at"),
            sla_status,
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    return db.query_one("SELECT * FROM sla_tracking WHERE id = ?", (sid,))


def _find_escalation_recipient(level: int, complaint: dict[str, Any]) -> tuple[str, int | None]:
    if level == 1:
        if complaint.get("assigned_officer_id"):
            return "officer", int(complaint["assigned_officer_id"])
        off = db.query_one("SELECT id FROM users WHERE role = 'officer' AND is_active = 1 ORDER BY id LIMIT 1")
        return "officer", int(off["id"]) if off else None
    if level == 2:
        sup = db.query_one("SELECT id FROM users WHERE role = 'supervisor' AND is_active = 1 ORDER BY id LIMIT 1")
        return "supervisor", int(sup["id"]) if sup else None
    adm = db.query_one("SELECT id FROM users WHERE role = 'admin' AND is_active = 1 ORDER BY id LIMIT 1")
    return "admin", int(adm["id"]) if adm else None


def _record_escalation_once(
    *,
    sla_row: dict[str, Any],
    complaint: dict[str, Any],
    level: int,
    reason: str,
) -> bool:
    existing = db.query_one(
        "SELECT id FROM sla_escalations WHERE sla_tracking_id = ? AND level = ?",
        (sla_row["id"], level),
    )
    if existing:
        return False

    role_target, target_uid = _find_escalation_recipient(level, complaint)
    db.insert(
        """INSERT INTO sla_escalations (sla_tracking_id, complaint_id, incident_id, level, notified_role, notified_user_id, reason)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (sla_row["id"], complaint["id"], complaint.get("incident_id"), level, role_target, target_uid, reason),
    )

    tid = complaint.get("tracking_id") or generate_tracking_id(int(complaint["id"]), complaint.get("created_at"))
    if target_uid:
        create_notification_once(
            user_id=target_uid,
            user_email="",
            title=f"SLA Level {level} Escalation — {tid}",
            message=reason,
            notif_type="sla_escalation",
            complaint_id=complaint["id"],
            incident_id=complaint.get("incident_id"),
            event_key=f"sla_lvl_{level}",
        )
    db.insert(
        """INSERT INTO audit_logs (actor, actor_role, action, entity, entity_id, details)
           VALUES ('SLA Escalation Engine', 'system', ?, 'Complaint', ?, ?)""",
        (f"SLA Level {level} Escalation", complaint["id"], reason[:400]),
    )
    tracking_hub.publish(
        event_type="sla_escalated",
        complaint_id=complaint["id"],
        incident_id=complaint.get("incident_id"),
        citizen_user_id=complaint.get("citizen_id"),
        payload={"tracking_id": tid, "level": level, "reason": reason},
    )
    return True


def _load_policies_cache() -> dict[tuple[str, str], dict[str, Any]]:
    rows = db.query_all("SELECT * FROM sla_policies ORDER BY id")
    cache: dict[tuple[str, str], dict[str, Any]] = {}
    for pol in rows:
        for jf in ("working_days", "holidays"):
            if isinstance(pol.get(jf), str):
                try:
                    pol[jf] = json.loads(pol[jf])
                except Exception:
                    pol[jf] = []
        cache[(str(pol.get("category", "")), str(pol.get("priority_level", "")))] = pol
    return cache


def evaluate_all_slas(now_override: datetime | None = None) -> dict[str, Any]:
    """Evaluate all open complaints against their SLA deadlines and trigger Levels 1/2/3 escalations.
    Never automatically closes complaints when deadlines expire.
    """
    now = now_override or datetime.now(timezone.utc)
    complaints = db.query_all(
        """SELECT id, incident_id, category, priority_level, status, department_id, ward,
                  citizen_id, citizen_email, officer_name, tracking_id, created_at,
                  work_started_at, resolved_at
           FROM complaints ORDER BY id ASC"""
    )
    sla_by_cid = {int(r["complaint_id"]): r for r in db.query_all("SELECT * FROM sla_tracking")}
    pol_cache = _load_policies_cache()
    default_fallback_pol = next(iter(pol_cache.values()), None)
    evaluated = 0
    escalated_count = 0

    for c in complaints:
        sla = sla_by_cid.get(int(c["id"])) or ensure_sla_for_complaint(c)
        if not sla:
            continue
        evaluated += 1
        st = normalize_status(c.get("status"))
        if st in ("Resolved", "Verified", "Rejected", "Cancelled"):
            if sla.get("sla_status") != "Met":
                db.execute(
                    "UPDATE sla_tracking SET sla_status = 'Met', resolved_at = COALESCE(resolved_at, ?), last_evaluated_at = ? WHERE id = ?",
                    (c.get("resolved_at") or now.isoformat(), now.isoformat(), sla["id"]),
                )
            continue

        cat_key = str(c.get("category") or "Default")
        pri_key = str(c.get("priority_level") or "Medium")
        pol = pol_cache.get((cat_key, pri_key)) or pol_cache.get(("Default", pri_key)) or default_fallback_pol
        if not pol or not pol.get("escalation_enabled", True):
            continue

        resp_due = _parse_dt(sla["response_due_at"])
        res_due = _parse_dt(sla.get("revised_resolution_at") or sla["resolution_due_at"])
        responded = bool(sla.get("responded_at") or c.get("work_started_at") or st in ("In Progress", "Officer Assigned"))
        reminder_hrs = float(pol.get("reminder_before_hours", 2.0))

        rem_res_hours = (res_due - now).total_seconds() / 3600.0
        rem_resp_hours = (resp_due - now).total_seconds() / 3600.0

        new_sla_status = "On Track"
        new_level = int(sla.get("escalation_level") or 0)
        tid = c.get("tracking_id") or generate_tracking_id(int(c["id"]), c.get("created_at"))

        # LEVEL 3: Severe overdue (>50% past resolution target or >4h overdue for Critical)
        overdue_hours = (now - res_due).total_seconds() / 3600.0
        crit_threshold = 2.0 if c.get("priority_level") == "Critical" else max(4.0, float(pol["resolution_target_hours"]) * 0.5)
        if overdue_hours >= crit_threshold:
            new_sla_status = "Escalated"
            new_level = max(new_level, 3)
            if _record_escalation_once(
                sla_row=sla,
                complaint=c,
                level=3,
                reason=f"{tid} ({c['category']}, {c['priority_level']}) exceeded resolution SLA by {overdue_hours:.1f}h — Department Admin notified.",
            ):
                escalated_count += 1

        # LEVEL 2: Response target missed OR resolution deadline passed -> Supervisor notification
        if (not responded and now > resp_due) or now > res_due:
            if new_sla_status != "Escalated":
                new_sla_status = "Overdue"
            new_level = max(new_level, 2)
            why = (
                f"{tid} missed resolution deadline ({res_due.strftime('%Y-%m-%d %H:%M UTC')}) — Supervisor notified."
                if now > res_due
                else f"{tid} missed initial response SLA ({resp_due.strftime('%Y-%m-%d %H:%M UTC')}) — Supervisor notified."
            )
            if _record_escalation_once(sla_row=sla, complaint=c, level=2, reason=why):
                escalated_count += 1

        # LEVEL 1: Reminder before deadline -> Assigned officer notification
        if new_level == 0 and (0 <= rem_res_hours <= reminder_hrs or (not responded and 0 <= rem_resp_hours <= reminder_hrs)):
            new_sla_status = "Due Soon"
            new_level = max(new_level, 1)
            if _record_escalation_once(
                sla_row=sla,
                complaint=c,
                level=1,
                reason=f"Reminder: {tid} is approaching its SLA target ({max(0.0, min(rem_res_hours, rem_resp_hours)):.1f}h remaining).",
            ):
                escalated_count += 1
        elif new_sla_status == "On Track" and rem_res_hours <= reminder_hrs:
            new_sla_status = "Due Soon"

        if new_sla_status != sla.get("sla_status") or new_level != int(sla.get("escalation_level") or 0):
            db.execute(
                "UPDATE sla_tracking SET sla_status = ?, escalation_level = ?, last_evaluated_at = ? WHERE id = ?",
                (new_sla_status, new_level, now.isoformat(), sla["id"]),
            )

    return {"evaluated": evaluated, "new_escalations": escalated_count, "evaluated_at": now.isoformat()}
