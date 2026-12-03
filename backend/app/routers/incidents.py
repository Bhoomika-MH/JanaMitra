"""Consolidated Incidents & Collective Complaint Intelligence human-review workflow."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..database import db
from ..security import AUTHORITY_ROLES, check_jurisdiction_access, get_current_user_optional, require_roles, sanitize_text
from ..services.realtime import tracking_hub
from ..services.tracking_service import create_notification_once, generate_tracking_id

router = APIRouter(prefix="/api/incidents", tags=["incidents"])


def _parse_incident(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    if isinstance(out.get("priority_factors"), str):
        try:
            out["priority_factors"] = json.loads(out["priority_factors"])
        except Exception:
            out["priority_factors"] = {}
    return out


@router.get("")
def list_incidents(user: dict | None = Depends(get_current_user_optional)):
    rows = db.query_all(
        """SELECT i.*, d.name AS department_name, d.code AS department_code, d.sla_hours
           FROM incidents i
           LEFT JOIN departments d ON d.id = i.department_id
           ORDER BY i.priority_score DESC, i.latest_report DESC"""
    )
    out = []
    for r in rows:
        if user and user.get("role") in ("officer", "supervisor"):
            if not check_jurisdiction_access(user, r.get("ward"), r.get("department_id")):
                continue
        item = _parse_incident(r)
        # Attach linked complaints (anonymized if citizen/unauthenticated)
        linked = db.query_all(
            """SELECT id, title, description, original_language, translated_text, category, severity,
                      status, lat, lng, address, ward, image_url, match_score, created_at, citizen_name
               FROM complaints WHERE incident_id = ? ORDER BY created_at ASC""",
            (r["id"],),
        )
        if not user or user.get("role") == "citizen":
            for l in linked:
                l["citizen_name"] = "Verified Citizen"
        item["linked_complaints"] = linked
        out.append(item)
    return out


@router.get("/merge-reviews/pending")
def list_pending_merge_reviews(user: dict = Depends(require_roles(*AUTHORITY_ROLES))):
    rows = db.query_all(
        """SELECT mr.*,
                  c.title AS complaint_title, c.description AS complaint_description,
                  c.original_language, c.translated_text, c.category AS complaint_category,
                  c.ward AS complaint_ward, c.lat AS complaint_lat, c.lng AS complaint_lng,
                  c.image_url AS complaint_image, c.created_at AS complaint_created_at,
                  inc.title AS incident_title, inc.ward AS incident_ward, inc.complaint_count AS incident_count,
                  cc.title AS candidate_complaint_title, cc.description AS candidate_complaint_description
           FROM incident_merge_reviews mr
           JOIN complaints c ON c.id = mr.complaint_id
           LEFT JOIN incidents inc ON inc.id = mr.candidate_incident_id
           LEFT JOIN complaints cc ON cc.id = mr.candidate_complaint_id
           ORDER BY CASE WHEN mr.status = 'pending_review' THEN 0 ELSE 1 END, mr.id DESC
           LIMIT 50"""
    )
    return [
        r for r in rows
        if check_jurisdiction_access(user, r.get("complaint_ward"), None)
    ]


class MergeReviewDecision(BaseModel):
    action: str = Field(..., pattern="^(approve|reject|merge|separate)$")
    target_incident_id: int | None = None
    note: str = Field(default="", max_length=500)


@router.post("/merge-reviews/{review_id}/decide")
def decide_merge_review(
    review_id: int,
    body: MergeReviewDecision,
    user: dict = Depends(require_roles(*AUTHORITY_ROLES)),
):
    mr = db.query_one("SELECT * FROM incident_merge_reviews WHERE id = ?", (review_id,))
    if not mr:
        raise HTTPException(status_code=404, detail="Merge review record not found.")

    comp = db.query_one("SELECT * FROM complaints WHERE id = ?", (mr["complaint_id"],))
    if not comp:
        raise HTTPException(status_code=404, detail="Associated complaint not found.")
    if not check_jurisdiction_access(user, comp.get("ward"), comp.get("department_id")):
        raise HTTPException(status_code=403, detail="Outside your jurisdiction.")

    now_iso = datetime.now(timezone.utc).isoformat()
    note = sanitize_text(body.note, 500)

    if body.action in ("approve", "merge"):
        inc_id = body.target_incident_id or mr.get("candidate_incident_id")
        if not inc_id and mr.get("candidate_complaint_id"):
            cand = db.query_one("SELECT * FROM complaints WHERE id = ?", (mr["candidate_complaint_id"],))
            if cand and cand.get("incident_id"):
                inc_id = cand["incident_id"]
            elif cand:
                inc_id = db.insert(
                    """INSERT INTO incidents (title, summary, category, status, priority_score, priority_level,
                       priority_factors, lat, lng, address, ward, complaint_count, affected_population,
                       department_id, officer_name, first_report, latest_report, is_demo)
                       VALUES (?, ?, ?, 'Under Investigation', ?, ?, ?, ?, ?, ?, ?, 2, 400, ?, ?, ?, ?, 0)""",
                    (
                        f"Cluster: {comp['category']} — {comp['ward']}",
                        f"Officer-approved consolidation of #{cand['id']} and #{comp['id']}.",
                        comp["category"],
                        max(comp["priority_score"], cand["priority_score"]),
                        comp["priority_level"],
                        comp.get("priority_factors", "{}"),
                        comp["lat"],
                        comp["lng"],
                        comp["address"] or cand["address"],
                        comp["ward"],
                        comp.get("department_id"),
                        comp.get("officer_name", ""),
                        cand["created_at"],
                        now_iso,
                    ),
                )
                db.execute("UPDATE complaints SET incident_id = ? WHERE id = ?", (inc_id, cand["id"]))

        if not inc_id:
            raise HTTPException(status_code=400, detail="No target incident available to merge into.")

        db.execute(
            "UPDATE complaints SET incident_id = ?, match_score = ?, updated_at = ? WHERE id = ?",
            (inc_id, mr["match_score"], now_iso, comp["id"]),
        )
        cnt_row = db.query_one("SELECT COUNT(*) AS cnt FROM complaints WHERE incident_id = ?", (inc_id,))
        cnt = int(cnt_row["cnt"]) if cnt_row else 1
        db.execute(
            "UPDATE incidents SET complaint_count = ?, latest_report = ?, updated_at = ? WHERE id = ?",
            (cnt, now_iso, now_iso, inc_id),
        )
        new_mr_status = "approved"
        audit_action = "Incident Merge Approved"
        if comp.get("citizen_email"):
            db.insert(
                """INSERT INTO notifications (user_id, user_email, title, message, type, complaint_id, incident_id)
                   VALUES (?, ?, ?, ?, 'cluster', ?, ?)""",
                (
                    comp.get("citizen_id"),
                    comp["citizen_email"],
                    f"Report #{comp['id']} linked to Incident #{inc_id}",
                    f"An officer confirmed your complaint shares the same root issue as Incident #{inc_id}.",
                    comp["id"],
                    inc_id,
                ),
            )

    elif body.action == "separate":
        old_inc_id = comp.get("incident_id") or mr.get("candidate_incident_id")
        db.execute(
            "UPDATE complaints SET incident_id = NULL, updated_at = ? WHERE id = ?",
            (now_iso, comp["id"]),
        )
        if old_inc_id:
            cnt_row = db.query_one("SELECT COUNT(*) AS cnt FROM complaints WHERE incident_id = ?", (old_inc_id,))
            cnt = int(cnt_row["cnt"]) if cnt_row else 0
            db.execute(
                "UPDATE incidents SET complaint_count = ?, updated_at = ? WHERE id = ?",
                (cnt, now_iso, old_inc_id),
            )
        new_mr_status = "separated"
        audit_action = "Complaint Separated From Incident"

    else:  # reject
        new_mr_status = "rejected"
        audit_action = "Incident Merge Rejected"

    db.execute(
        """UPDATE incident_merge_reviews SET status = ?, reviewed_by = ?, review_note = ?, reviewed_at = ?
           WHERE id = ?""",
        (new_mr_status, user["id"], note, now_iso, review_id),
    )
    db.insert(
        """INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details)
           VALUES (?, ?, ?, ?, 'IncidentMergeReview', ?, ?)""",
        (
            user["id"],
            user["name"],
            user["role"],
            audit_action,
            review_id,
            f"Complaint #{comp['id']} • Action={body.action} • {note}",
        ),
    )
    tracking_hub.publish(
        event_type="incident_updated",
        complaint_id=comp["id"],
        incident_id=comp.get("incident_id") or mr.get("candidate_incident_id"),
        citizen_user_id=comp.get("citizen_id"),
        payload={"action": body.action, "status": new_mr_status},
    )
    return {"ok": True, "review_id": review_id, "status": new_mr_status}


class SeparateRequest(BaseModel):
    complaint_id: int
    reason: str = Field(default="Separated after officer verification", max_length=400)


@router.post("/{incident_id}/separate-complaint")
def separate_complaint_from_incident(
    incident_id: int,
    body: SeparateRequest,
    user: dict = Depends(require_roles(*AUTHORITY_ROLES)),
):
    comp = db.query_one(
        "SELECT * FROM complaints WHERE id = ? AND incident_id = ?",
        (body.complaint_id, incident_id),
    )
    if not comp:
        raise HTTPException(status_code=404, detail="Complaint is not linked to this incident.")
    if not check_jurisdiction_access(user, comp.get("ward"), comp.get("department_id")):
        raise HTTPException(status_code=403, detail="Outside your jurisdiction.")

    now_iso = datetime.now(timezone.utc).isoformat()
    db.execute("UPDATE complaints SET incident_id = NULL, updated_at = ? WHERE id = ?", (now_iso, comp["id"]))
    cnt_row = db.query_one("SELECT COUNT(*) AS cnt FROM complaints WHERE incident_id = ?", (incident_id,))
    db.execute(
        "UPDATE incidents SET complaint_count = ?, updated_at = ? WHERE id = ?",
        (int(cnt_row["cnt"]) if cnt_row else 0, now_iso, incident_id),
    )
    db.insert(
        """INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details)
           VALUES (?, ?, ?, 'Complaint Separated', 'Incident', ?, ?)""",
        (user["id"], user["name"], user["role"], incident_id, f"Separated complaint #{comp['id']}: {sanitize_text(body.reason, 300)}"),
    )
    tracking_hub.publish(
        event_type="incident_updated",
        complaint_id=comp["id"],
        incident_id=incident_id,
        citizen_user_id=comp.get("citizen_id"),
        payload={"action": "separate"},
    )
    return {"ok": True, "incident_id": incident_id, "separated_complaint_id": comp["id"]}


class IncidentUpdate(BaseModel):
    status: str | None = None
    department_id: int | None = None
    officer_name: str | None = Field(default=None, max_length=120)
    priority_score: int | None = Field(default=None, ge=1, le=100)
    priority_level: str | None = None
    override_reason: str | None = Field(default=None, max_length=400)
    note: str = Field(default="", max_length=500)


@router.put("/{incident_id}")
def update_incident(
    incident_id: int,
    body: IncidentUpdate,
    user: dict = Depends(require_roles(*AUTHORITY_ROLES)),
):
    inc = db.query_one("SELECT * FROM incidents WHERE id = ?", (incident_id,))
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found.")
    if not check_jurisdiction_access(user, inc.get("ward"), inc.get("department_id")):
        raise HTTPException(status_code=403, detail="Outside your jurisdiction.")

    now_iso = datetime.now(timezone.utc).isoformat()
    updates: dict[str, Any] = {"updated_at": now_iso}
    if body.status:
        updates["status"] = body.status
    if body.department_id is not None:
        updates["department_id"] = body.department_id
    if body.officer_name is not None:
        updates["officer_name"] = sanitize_text(body.officer_name, 120)
    if body.priority_score is not None:
        if not (body.override_reason or "").strip():
            raise HTTPException(status_code=400, detail="Override reason required to change incident priority.")
        updates["priority_score"] = body.priority_score
        updates["priority_level"] = body.priority_level or (
            "Critical" if body.priority_score >= 80 else "High" if body.priority_score >= 62 else "Medium" if body.priority_score >= 40 else "Low"
        )

    set_clause = ", ".join(f"{k} = ?" for k in updates)
    db.execute(f"UPDATE incidents SET {set_clause} WHERE id = ?", (*updates.values(), incident_id))
    db.insert(
        """INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details)
           VALUES (?, ?, ?, 'Incident Updated', 'Incident', ?, ?)""",
        (user["id"], user["name"], user["role"], incident_id, json.dumps(updates)[:400]),
    )

    if body.status and body.status != inc.get("status"):
        dept_row = db.query_one("SELECT name FROM departments WHERE id = ?", (body.department_id or inc.get("department_id"),))
        dept_name = dept_row["name"] if dept_row else ""
        public_note = sanitize_text(
            body.note or f"Consolidated Incident #{incident_id} status updated from {inc.get('status')} to {body.status}.",
            500,
        )
        db.insert(
            """INSERT INTO incident_status_history (incident_id, from_status, to_status, changed_by, actor_role, department_name, note, is_public)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1)""",
            (incident_id, inc.get("status", ""), body.status, user["id"], user["role"], dept_name, public_note),
        )

        # Propagate public status milestone & notification to all linked complaints (preserving each individual complaint's separate history)
        linked = db.query_all(
            "SELECT id, tracking_id, citizen_id, citizen_email, status, created_at FROM complaints WHERE incident_id = ?",
            (incident_id,),
        )
        for lc in linked:
            if body.status == "Resolved" and lc.get("status") not in ("Resolved", "Verified"):
                db.execute(
                    "UPDATE complaints SET status = 'Resolved', resolved_at = ?, resolution_submitted_at = COALESCE(resolution_submitted_at, ?), last_public_update = ?, updated_at = ? WHERE id = ?",
                    (now_iso, now_iso, public_note, now_iso, lc["id"]),
                )
            elif body.status == "In Progress" and lc.get("status") not in ("In Progress", "Resolved", "Verified"):
                db.execute(
                    "UPDATE complaints SET status = 'In Progress', work_started_at = COALESCE(work_started_at, ?), last_public_update = ?, updated_at = ? WHERE id = ?",
                    (now_iso, public_note, now_iso, lc["id"]),
                )
            else:
                db.execute(
                    "UPDATE complaints SET last_public_update = ?, updated_at = ? WHERE id = ?",
                    (public_note, now_iso, lc["id"]),
                )

            tid = lc.get("tracking_id") or generate_tracking_id(int(lc["id"]), lc.get("created_at"))
            if lc.get("citizen_email"):
                create_notification_once(
                    user_id=lc.get("citizen_id"),
                    user_email=lc["citizen_email"],
                    title=f"{tid}: Incident #{incident_id} → {body.status}",
                    message=public_note,
                    notif_type="incident_update",
                    complaint_id=lc["id"],
                    incident_id=incident_id,
                    event_key=f"inc_{incident_id}_{body.status}",
                )
            tracking_hub.publish(
                event_type="incident_updated",
                complaint_id=lc["id"],
                incident_id=incident_id,
                citizen_user_id=lc.get("citizen_id"),
                payload={"tracking_id": tid, "incident_status": body.status, "note": public_note},
            )
    else:
        # Synchronize department/officer/priority changes and notify connected dashboards
        linked = db.query_all(
            "SELECT id, tracking_id, citizen_id, created_at FROM complaints WHERE incident_id = ?",
            (incident_id,),
        )
        if body.department_id is not None or body.officer_name is not None:
            for lc in linked:
                db.execute(
                    """UPDATE complaints
                       SET department_id = COALESCE(?, department_id),
                           officer_name = COALESCE(?, officer_name),
                           updated_at = ?
                       WHERE id = ?""",
                    (body.department_id, sanitize_text(body.officer_name, 120) if body.officer_name is not None else None, now_iso, lc["id"]),
                )
        for lc in linked:
            tid = lc.get("tracking_id") or generate_tracking_id(int(lc["id"]), lc.get("created_at"))
            tracking_hub.publish(
                event_type="incident_updated",
                complaint_id=lc["id"],
                incident_id=incident_id,
                citizen_user_id=lc.get("citizen_id"),
                payload={"tracking_id": tid, "action": "updated"},
            )
        if not linked:
            tracking_hub.publish(event_type="incident_updated", incident_id=incident_id, payload={"action": "updated"})

    return _parse_incident(db.query_one("SELECT * FROM incidents WHERE id = ?", (incident_id,)))
