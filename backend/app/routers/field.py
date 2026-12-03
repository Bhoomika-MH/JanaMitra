"""Field Officer Mobile Application APIs: Assigned Tasks, Inspections, and Safe Offline Sync."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ..database import db
from ..security import AUTHORITY_ROLES, check_jurisdiction_access, require_roles, sanitize_text
from ..services.realtime import tracking_hub
from ..services.sla_service import ensure_sla_for_complaint, evaluate_all_slas
from ..services.tracking_service import create_notification_once, generate_tracking_id, normalize_status, validate_transition
from ..services.vision_verify import compare_before_after
from ..config import UPLOAD_DIR
from pathlib import Path

router = APIRouter(prefix="/api/field", tags=["field_officer"])


@router.get("/tasks")
def list_field_tasks(
    view: str = Query(default="pending", pattern="^(pending|completed|all)$"),
    priority: str | None = None,
    ward: str | None = None,
    deadline_status: str | None = None,
    user: dict = Depends(require_roles(*AUTHORITY_ROLES)),
):
    evaluate_all_slas()
    rows = db.query_all(
        """SELECT c.*, d.name AS department_name, d.code AS department_code,
                  s.response_due_at, s.resolution_due_at, s.sla_status, s.escalation_level, s.revised_resolution_at
           FROM complaints c
           LEFT JOIN departments d ON d.id = c.department_id
           LEFT JOIN sla_tracking s ON s.complaint_id = c.id
           ORDER BY COALESCE(s.escalation_level, 0) DESC, c.priority_score DESC, c.created_at DESC"""
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        if not check_jurisdiction_access(user, r.get("ward"), r.get("department_id")):
            continue
        st = normalize_status(r.get("status"))
        is_completed = st in ("Resolved", "Verified", "Rejected", "Cancelled")
        if view == "pending" and is_completed:
            continue
        if view == "completed" and not is_completed:
            continue
        if priority and priority != "All" and r.get("priority_level") != priority:
            continue
        if ward and ward != "All Wards" and r.get("ward") != ward:
            continue
        if deadline_status and deadline_status != "All" and r.get("sla_status") != deadline_status:
            continue

        inspections = db.query_all(
            "SELECT * FROM officer_inspections WHERE complaint_id = ? ORDER BY id DESC LIMIT 5",
            (r["id"],),
        )
        for insp in inspections:
            if isinstance(insp.get("evidence_urls"), str):
                try:
                    insp["evidence_urls"] = json.loads(insp["evidence_urls"])
                except Exception:
                    insp["evidence_urls"] = []

        item = dict(r)
        item.pop("embedding", None)
        item["status"] = st
        item["tracking_id"] = r.get("tracking_id") or generate_tracking_id(int(r["id"]), r.get("created_at"))
        item["inspections"] = inspections
        out.append(item)

    return out


class InspectionPayload(BaseModel):
    complaint_id: int
    client_mutation_id: str | None = Field(default=None, max_length=120)
    base_updated_at: str = Field(default="", max_length=64)
    gps_lat: float | None = None
    gps_lng: float | None = None
    remarks: str = Field(..., min_length=3, max_length=2000)
    evidence_urls: list[str] = Field(default=[])
    work_status: str | None = Field(default=None, max_length=40)
    after_image_url: str | None = Field(default=None, max_length=400)


def _process_inspection_mutation(body: InspectionPayload, user: dict[str, Any]) -> dict[str, Any]:
    # 1. Idempotency check to prevent duplicate offline syncs
    if body.client_mutation_id:
        dup = db.query_one(
            "SELECT * FROM officer_inspections WHERE client_mutation_id = ?",
            (body.client_mutation_id,),
        )
        if dup:
            return {"status": "duplicate_ignored", "inspection_id": dup["id"], "complaint_id": body.complaint_id}

    comp = db.query_one(
        """SELECT c.*, d.name AS department_name FROM complaints c
           LEFT JOIN departments d ON d.id = c.department_id WHERE c.id = ?""",
        (body.complaint_id,),
    )
    if not comp:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    if not check_jurisdiction_access(user, comp.get("ward"), comp.get("department_id")):
        raise HTTPException(status_code=403, detail="Complaint outside your jurisdiction.")

    # 2. Conflict check for offline optimistic concurrency
    if body.base_updated_at and comp.get("updated_at") and body.base_updated_at != comp["updated_at"]:
        if body.work_status and normalize_status(comp.get("status")) in ("Verified", "Cancelled", "Rejected"):
            return {
                "status": "conflict",
                "reason": f"Complaint was already finalized as '{comp['status']}' on server.",
                "complaint_id": body.complaint_id,
                "server_updated_at": comp["updated_at"],
            }

    now_iso = datetime.now(timezone.utc).isoformat()
    remarks = sanitize_text(body.remarks, 2000)
    cur_status = normalize_status(comp.get("status"))
    new_status = normalize_status(body.work_status) if body.work_status else cur_status

    if body.work_status and new_status != cur_status:
        if new_status == "Verified":
            return {"status": "conflict", "reason": "Field officers cannot self-verify resolutions.", "complaint_id": body.complaint_id}
        ok, err_msg = validate_transition(cur_status, new_status)
        if not ok:
            return {"status": "conflict", "reason": err_msg, "complaint_id": body.complaint_id}
        if new_status == "Resolved" and len(remarks) < 5:
            return {"status": "conflict", "reason": "Resolution remarks required when marking Resolved.", "complaint_id": body.complaint_id}

    clean_urls = [sanitize_text(u, 400) for u in body.evidence_urls[:6]]
    insp_id = db.insert(
        """INSERT INTO officer_inspections (complaint_id, incident_id, officer_id, client_mutation_id,
           base_updated_at, gps_lat, gps_lng, remarks, evidence_urls, work_status, sync_status, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'synced', ?)""",
        (
            body.complaint_id,
            comp.get("incident_id"),
            user["id"],
            body.client_mutation_id,
            body.base_updated_at,
            body.gps_lat,
            body.gps_lng,
            remarks,
            json.dumps(clean_urls),
            new_status,
            now_iso,
        ),
    )

    # Update complaint status, progress photos, and timestamps
    photos = []
    if isinstance(comp.get("progress_photos"), str):
        try:
            photos = json.loads(comp["progress_photos"])
        except Exception:
            photos = []
    for u in clean_urls:
        photos.append({"url": u, "caption": f"Field inspection: {remarks[:120]}", "uploaded_at": now_iso})

    db.execute(
        """UPDATE complaints SET status = ?, officer_name = COALESCE(NULLIF(officer_name, ''), ?),
           assigned_officer_id = COALESCE(assigned_officer_id, ?),
           officer_assigned_at = COALESCE(officer_assigned_at, ?),
           work_started_at = CASE WHEN ? = 'In Progress' THEN COALESCE(work_started_at, ?) ELSE work_started_at END,
           resolved_at = CASE WHEN ? = 'Resolved' THEN ? ELSE resolved_at END,
           resolution_submitted_at = CASE WHEN ? = 'Resolved' THEN COALESCE(resolution_submitted_at, ?) ELSE resolution_submitted_at END,
           resolution_notes = CASE WHEN ? = 'Resolved' THEN ? ELSE resolution_notes END,
           progress_photos = ?, last_public_update = ?, updated_at = ?
           WHERE id = ?""",
        (
            new_status,
            user["name"],
            user["id"],
            now_iso,
            new_status,
            now_iso,
            new_status,
            now_iso,
            new_status,
            now_iso,
            new_status,
            remarks,
            json.dumps(photos),
            remarks,
            now_iso,
            body.complaint_id,
        ),
    )

    # Update SLA responded_at
    sla = ensure_sla_for_complaint(comp)
    if sla and not sla.get("responded_at"):
        db.execute("UPDATE sla_tracking SET responded_at = ? WHERE id = ?", (now_iso, sla["id"]))

    # Optional after-repair AI visual comparison
    if body.after_image_url:
        before_ref = comp.get("image_url", "")
        after_ref = sanitize_text(body.after_image_url, 400)
        b_path = str(UPLOAD_DIR / Path(before_ref).name) if before_ref.startswith("/api/media/files/") else before_ref
        a_path = str(UPLOAD_DIR / Path(after_ref).name) if after_ref.startswith("/api/media/files/") else after_ref
        ver = compare_before_after(b_path or None, a_path or None, category=comp.get("category", "Roads"))
        db.insert(
            """INSERT INTO resolution_evidence (complaint_id, incident_id, before_url, after_url,
               ai_change_score, ai_visual_diff_summary, ai_status, human_verified)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
            (
                body.complaint_id,
                comp.get("incident_id"),
                before_ref,
                after_ref,
                ver["ai_change_score"],
                ver["ai_visual_diff_summary"],
                ver["ai_status"],
            ),
        )

    ev_type = (
        "resolution_uploaded" if new_status == "Resolved"
        else "work_started" if new_status == "In Progress"
        else "inspection_completed"
    )
    db.insert(
        """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name,
           actor_role, note, is_public, event_type, department_name, evidence_url)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)""",
        (
            body.complaint_id,
            comp.get("incident_id"),
            cur_status,
            new_status,
            user["id"],
            user["name"],
            user["role"],
            remarks,
            ev_type,
            comp.get("department_name") or "",
            body.after_image_url or (clean_urls[0] if clean_urls else ""),
        ),
    )
    db.insert(
        "INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details) VALUES (?, ?, ?, 'Field Inspection Recorded', 'Complaint', ?, ?)",
        (user["id"], user["name"], user["role"], body.complaint_id, remarks[:300]),
    )

    tid = comp.get("tracking_id") or generate_tracking_id(body.complaint_id, comp.get("created_at"))
    if comp.get("citizen_email"):
        create_notification_once(
            user_id=comp.get("citizen_id"),
            user_email=comp["citizen_email"],
            title=f"{tid}: Field Update ({new_status})",
            message=remarks,
            notif_type="progress",
            complaint_id=body.complaint_id,
            incident_id=comp.get("incident_id"),
            event_key=f"field_{insp_id}",
        )
    tracking_hub.publish(
        event_type="complaint_updated",
        complaint_id=body.complaint_id,
        incident_id=comp.get("incident_id"),
        citizen_user_id=comp.get("citizen_id"),
        payload={"tracking_id": tid, "status": new_status, "note": remarks},
    )
    return {"status": "synced", "inspection_id": insp_id, "complaint_id": body.complaint_id, "new_status": new_status}


@router.post("/inspections")
def record_field_inspection(body: InspectionPayload, user: dict = Depends(require_roles(*AUTHORITY_ROLES))):
    res = _process_inspection_mutation(body, user)
    if res["status"] == "conflict":
        raise HTTPException(status_code=409, detail=res["reason"])
    return res


class OfflineSyncBatch(BaseModel):
    mutations: list[InspectionPayload] = Field(..., max_length=50)


@router.post("/sync")
def sync_offline_mutations(body: OfflineSyncBatch, user: dict = Depends(require_roles(*AUTHORITY_ROLES))):
    results = []
    for m in body.mutations:
        try:
            results.append(_process_inspection_mutation(m, user))
        except HTTPException as exc:
            results.append({"status": "error", "complaint_id": m.complaint_id, "reason": exc.detail})
    return {"processed": len(results), "results": results}
