"""Real-time Complaint Tracking APIs: WebSocket, SSE, My Tracking Dashboard, Visual Timeline,
Public Action History, Reopening, Citizen Feedback, Evidence Uploads, and Notification Controls.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..config import UPLOAD_DIR
from ..database import db
from ..security import (
    AUTHORITY_ROLES,
    check_jurisdiction_access,
    decode_access_token,
    get_current_user,
    require_roles,
    sanitize_text,
)
from ..services.realtime import tracking_hub
from ..services.tracking_service import (
    build_tracking_detail,
    build_visual_timeline,
    create_notification_once,
    generate_tracking_id,
    get_public_action_history,
    normalize_status,
    validate_transition,
)
from ..services.vision_verify import compare_before_after

router = APIRouter(tags=["tracking"])


def _fetch_authorized_complaint(complaint_id: int, user: dict[str, Any]) -> dict[str, Any]:
    row = db.query_one(
        """SELECT c.*, d.name AS department_name, d.code AS department_code, d.sla_hours
           FROM complaints c
           LEFT JOIN departments d ON d.id = c.department_id
           WHERE c.id = ?""",
        (complaint_id,),
    )
    if not row:
        raise HTTPException(status_code=404, detail="Complaint not found.")

    if user["role"] == "citizen":
        if row.get("citizen_id") != user["id"] and row.get("citizen_email", "").lower() != user["email"].lower():
            raise HTTPException(status_code=403, detail="You are not authorised to view this complaint.")
    elif user["role"] in ("officer", "supervisor"):
        if not check_jurisdiction_access(user, row.get("ward"), row.get("department_id")):
            raise HTTPException(status_code=403, detail="Complaint lies outside your authorised jurisdiction.")
    return row


def _user_from_token_param(token: str) -> dict[str, Any]:
    payload = decode_access_token(token)
    return {
        "id": int(payload["sub"]),
        "email": payload["email"],
        "name": payload["name"],
        "role": payload["role"],
        "ward": payload.get("ward", "All Wards"),
        "department_id": payload.get("department_id"),
    }


@router.websocket("/api/ws/tracking")
async def tracking_websocket(websocket: WebSocket, token: str = Query(...)):
    try:
        user = _user_from_token_param(token)
    except HTTPException:
        await websocket.close(code=4001)
        return

    await websocket.accept()
    loop = asyncio.get_running_loop()
    tracking_hub.register_ws(user["id"], user["role"], websocket, loop)
    try:
        await websocket.send_text(json.dumps({
            "type": "connected",
            "transport": "websocket",
            "user_id": user["id"],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }))
        while True:
            # Keep connection alive and handle client ping
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        pass
    finally:
        tracking_hub.unregister_ws(user["id"], user["role"], websocket, loop)


@router.get("/api/tracking/stream")
async def tracking_sse(token: str = Query(...)):
    user = _user_from_token_param(token)
    loop = asyncio.get_running_loop()
    queue = tracking_hub.register_sse(user["id"], user["role"], loop)

    async def event_generator():
        try:
            yield f"data: {json.dumps({'type': 'connected', 'transport': 'sse', 'user_id': user['id']})}\n\n"
            while True:
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=20.0)
                    yield f"data: {msg}\n\n"
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            tracking_hub.unregister_sse(user["id"], queue, loop)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


@router.get("/api/complaints/my")
def my_complaints(
    q: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    category: str | None = None,
    priority: str | None = None,
    sort: str = Query(default="newest"),
    user: dict = Depends(get_current_user),
):
    rows = db.query_all(
        """SELECT c.*, d.name AS department_name, d.code AS department_code, d.sla_hours
           FROM complaints c
           LEFT JOIN departments d ON d.id = c.department_id
           WHERE c.citizen_id = ? OR LOWER(c.citizen_email) = LOWER(?)
           ORDER BY c.created_at DESC""",
        (user["id"], user["email"]),
    )

    out = []
    for r in rows:
        norm_st = normalize_status(r.get("status"))
        if status_filter and status_filter != "All":
            if status_filter == "Active":
                if norm_st in ("Resolved", "Verified", "Rejected", "Cancelled"):
                    continue
            elif norm_st != normalize_status(status_filter):
                continue
        if category and category != "All" and r.get("category") != category:
            continue
        if priority and priority != "All" and r.get("priority_level") != priority:
            continue

        tid = r.get("tracking_id") or generate_tracking_id(int(r["id"]), r.get("created_at"))
        if q:
            ql = q.strip().lower()
            hay = f"{tid} {r['id']} {r.get('title','')} {r.get('category','')} {r.get('ward','')} {r.get('address','')}".lower()
            if ql not in hay:
                continue

        out.append({
            "id": r["id"],
            "tracking_id": tid,
            "title": r["title"],
            "category": r["category"],
            "created_at": r["created_at"],
            "updated_at": r.get("updated_at") or r["created_at"],
            "ward": r.get("ward", ""),
            "address": r.get("address", ""),
            "lat": r["lat"],
            "lng": r["lng"],
            "status": norm_st,
            "priority_level": r.get("priority_level", "Medium"),
            "priority_score": r.get("priority_score", 50),
            "department_name": r.get("department_name") or "Pending Assignment",
            "expected_resolution_at": r.get("expected_resolution_at") or None,
            "incident_id": r.get("incident_id"),
            "reopen_count": int(r.get("reopen_count") or 0),
            "last_public_update": r.get("last_public_update") or "",
            "image_url": r.get("image_url") or "",
        })

    if sort == "oldest":
        out.sort(key=lambda x: str(x["created_at"]))
    elif sort == "updated":
        out.sort(key=lambda x: str(x["updated_at"]), reverse=True)
    elif sort == "priority":
        out.sort(key=lambda x: int(x["priority_score"]), reverse=True)
    else:
        out.sort(key=lambda x: str(x["created_at"]), reverse=True)

    return out


@router.get("/api/complaints/{complaint_id}/tracking")
def get_complaint_tracking(complaint_id: int, user: dict = Depends(get_current_user)):
    row = _fetch_authorized_complaint(complaint_id, user)
    return build_tracking_detail(row, user["role"])


@router.get("/api/complaints/{complaint_id}/timeline")
def get_complaint_timeline(complaint_id: int, user: dict = Depends(get_current_user)):
    row = _fetch_authorized_complaint(complaint_id, user)
    history = db.query_all("SELECT * FROM status_history WHERE complaint_id = ? ORDER BY id ASC", (complaint_id,))
    evidence = db.query_all("SELECT * FROM resolution_evidence WHERE complaint_id = ? ORDER BY id DESC", (complaint_id,))
    return build_visual_timeline(row, history, evidence)


@router.get("/api/complaints/{complaint_id}/history")
def get_complaint_history(complaint_id: int, user: dict = Depends(get_current_user)):
    row = _fetch_authorized_complaint(complaint_id, user)
    return get_public_action_history(complaint_id, row.get("incident_id"))


class ReopenRequest(BaseModel):
    reason: str = Field(..., min_length=5, max_length=1000)
    evidence_url: str = Field(default="", max_length=400)


@router.post("/api/complaints/{complaint_id}/reopen")
def reopen_complaint(complaint_id: int, body: ReopenRequest, user: dict = Depends(get_current_user)):
    row = _fetch_authorized_complaint(complaint_id, user)
    if user["role"] == "citizen" and row.get("citizen_id") != user["id"] and row.get("citizen_email", "").lower() != user["email"].lower():
        raise HTTPException(status_code=403, detail="Only the reporting citizen or an authorised officer can reopen this complaint.")

    cur_status = normalize_status(row.get("status"))
    ok, msg = validate_transition(cur_status, "Reopened")
    if not ok:
        raise HTTPException(status_code=400, detail=msg)

    reason = sanitize_text(body.reason, 1000)
    ev_url = sanitize_text(body.evidence_url, 400)
    now_iso = datetime.now(timezone.utc).isoformat()
    new_reopen_cnt = int(row.get("reopen_count") or 0) + 1

    db.execute(
        """UPDATE complaints SET status = 'Reopened', reopen_count = ?, last_public_update = ?, updated_at = ?
           WHERE id = ?""",
        (new_reopen_cnt, f"Reopened by citizen: {reason}", now_iso, complaint_id),
    )
    db.insert(
        """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name,
           actor_role, note, is_public, event_type, department_name, evidence_url)
           VALUES (?, ?, ?, 'Reopened', ?, ?, ?, ?, 1, 'reopened', ?, ?)""",
        (
            complaint_id,
            row.get("incident_id"),
            cur_status,
            user["id"],
            user["name"],
            user["role"],
            f"Reopening requested: {reason}",
            row.get("department_name") or "",
            ev_url,
        ),
    )
    db.insert(
        """INSERT INTO feedback (complaint_id, citizen_id, citizen_email, rating, comment, verified, reopen_reason, evidence_url)
           VALUES (?, ?, ?, 1, ?, 0, ?, ?)""",
        (complaint_id, user["id"], user["email"], reason, reason, ev_url),
    )
    db.insert(
        """INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details)
           VALUES (?, ?, ?, 'Complaint Reopened', 'Complaint', ?, ?)""",
        (user["id"], user["name"], user["role"], complaint_id, reason[:300]),
    )

    tid = row.get("tracking_id") or generate_tracking_id(complaint_id, row.get("created_at"))
    # Notify citizen (dedup per reopen count) & notify department officer if assigned
    create_notification_once(
        user_id=row.get("citizen_id"),
        user_email=row.get("citizen_email") or user["email"],
        title=f"{tid} Reopened",
        message=f"Your reopening request was recorded: {reason}",
        notif_type="reopened",
        complaint_id=complaint_id,
        incident_id=row.get("incident_id"),
        event_key=f"reopened_{new_reopen_cnt}",
    )
    if row.get("assigned_officer_id"):
        create_notification_once(
            user_id=row["assigned_officer_id"],
            user_email="",
            title=f"Citizen Reopened {tid}",
            message=f"Citizen reported issue unresolved: {reason}",
            notif_type="reopened",
            complaint_id=complaint_id,
            incident_id=row.get("incident_id"),
            event_key=f"officer_reopened_{new_reopen_cnt}",
        )

    tracking_hub.publish(
        event_type="complaint_updated",
        complaint_id=complaint_id,
        incident_id=row.get("incident_id"),
        citizen_user_id=row.get("citizen_id"),
        payload={"tracking_id": tid, "status": "Reopened", "reopen_count": new_reopen_cnt},
    )
    updated = _fetch_authorized_complaint(complaint_id, user)
    return build_tracking_detail(updated, user["role"])


class CitizenFeedbackRequest(BaseModel):
    rating: int = Field(default=5, ge=1, le=5)
    comment: str = Field(default="", max_length=1000)
    verified: bool = True
    reopen_reason: str = Field(default="", max_length=1000)
    evidence_url: str = Field(default="", max_length=400)


@router.post("/api/complaints/{complaint_id}/feedback", status_code=status.HTTP_201_CREATED)
def submit_complaint_feedback(complaint_id: int, body: CitizenFeedbackRequest, user: dict = Depends(get_current_user)):
    row = _fetch_authorized_complaint(complaint_id, user)
    if user["role"] == "citizen" and row.get("citizen_id") != user["id"] and row.get("citizen_email", "").lower() != user["email"].lower():
        raise HTTPException(status_code=403, detail="You can only review your own complaints.")

    if not body.verified:
        return reopen_complaint(
            complaint_id,
            ReopenRequest(reason=body.reopen_reason or body.comment or "Issue still persists", evidence_url=body.evidence_url),
            user,
        )

    cur_status = normalize_status(row.get("status"))
    if cur_status not in ("Resolved", "Verified"):
        raise HTTPException(status_code=400, detail="Only resolved complaints can be verified by the citizen.")

    now_iso = datetime.now(timezone.utc).isoformat()
    comment = sanitize_text(body.comment or "Citizen confirmed issue is resolved.", 1000)
    db.insert(
        """INSERT INTO feedback (complaint_id, citizen_id, citizen_email, rating, comment, verified, evidence_url)
           VALUES (?, ?, ?, ?, ?, 1, ?)""",
        (complaint_id, user["id"], user["email"], body.rating, comment, sanitize_text(body.evidence_url, 400)),
    )
    db.execute(
        """UPDATE complaints SET status = 'Verified', verified_at = ?, last_public_update = ?, updated_at = ?
           WHERE id = ?""",
        (now_iso, f"Verified by citizen ({body.rating}/5): {comment}", now_iso, complaint_id),
    )
    db.execute(
        """UPDATE resolution_evidence SET human_verified = 1, verified_by = ?, verification_note = ?, verified_at = ?
           WHERE complaint_id = ?""",
        (user["id"], comment[:400], now_iso, complaint_id),
    )
    db.insert(
        """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name,
           actor_role, note, is_public, event_type, department_name)
           VALUES (?, ?, ?, 'Verified', ?, ?, 'citizen', ?, 1, 'resolution_verified', ?)""",
        (complaint_id, row.get("incident_id"), cur_status, user["id"], user["name"], comment, row.get("department_name") or ""),
    )
    db.insert(
        """INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details)
           VALUES (?, ?, ?, 'Resolution Verified by Citizen', 'Complaint', ?, ?)""",
        (user["id"], user["name"], user["role"], complaint_id, f"Rating {body.rating}/5: {comment[:200]}"),
    )

    tid = row.get("tracking_id") or generate_tracking_id(complaint_id, row.get("created_at"))
    create_notification_once(
        user_id=row.get("citizen_id"),
        user_email=row.get("citizen_email") or user["email"],
        title=f"{tid} Verified",
        message="Thank you! Resolution has been verified and closed.",
        notif_type="verified",
        complaint_id=complaint_id,
        incident_id=row.get("incident_id"),
        event_key="verified",
    )
    tracking_hub.publish(
        event_type="complaint_updated",
        complaint_id=complaint_id,
        incident_id=row.get("incident_id"),
        citizen_user_id=row.get("citizen_id"),
        payload={"tracking_id": tid, "status": "Verified"},
    )
    return build_tracking_detail(_fetch_authorized_complaint(complaint_id, user), user["role"])


class RespondInfoRequest(BaseModel):
    response_text: str = Field(..., min_length=3, max_length=2000)
    evidence_url: str = Field(default="", max_length=400)


@router.post("/api/complaints/{complaint_id}/respond-info")
def respond_to_info_request(complaint_id: int, body: RespondInfoRequest, user: dict = Depends(get_current_user)):
    row = _fetch_authorized_complaint(complaint_id, user)
    cur_status = normalize_status(row.get("status"))
    if cur_status != "Needs Information":
        raise HTTPException(status_code=400, detail="Complaint is not currently awaiting citizen information.")

    now_iso = datetime.now(timezone.utc).isoformat()
    text = sanitize_text(body.response_text, 2000)
    ev_url = sanitize_text(body.evidence_url, 400)
    db.execute(
        "UPDATE complaints SET status = 'Under Review', last_public_update = ?, updated_at = ? WHERE id = ?",
        (f"Citizen provided additional info: {text[:180]}", now_iso, complaint_id),
    )
    db.insert(
        """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name,
           actor_role, note, is_public, event_type, department_name, evidence_url)
           VALUES (?, ?, 'Needs Information', 'Under Review', ?, ?, 'citizen', ?, 1, 'info_provided', ?, ?)""",
        (complaint_id, row.get("incident_id"), user["id"], user["name"], text, row.get("department_name") or "", ev_url),
    )
    tracking_hub.publish(
        event_type="complaint_updated",
        complaint_id=complaint_id,
        incident_id=row.get("incident_id"),
        citizen_user_id=row.get("citizen_id"),
        payload={"status": "Under Review"},
    )
    return build_tracking_detail(_fetch_authorized_complaint(complaint_id, user), user["role"])


class EvidenceUploadPayload(BaseModel):
    evidence_type: str = Field(default="resolution", pattern="^(progress|resolution)$")
    photo_url: str = Field(..., min_length=4, max_length=400)
    description: str = Field(..., min_length=4, max_length=1000)
    mark_resolved: bool = False


@router.post("/api/complaints/{complaint_id}/evidence")
def upload_tracking_evidence(
    complaint_id: int,
    body: EvidenceUploadPayload,
    user: dict = Depends(require_roles(*AUTHORITY_ROLES)),
):
    row = _fetch_authorized_complaint(complaint_id, user)
    now_iso = datetime.now(timezone.utc).isoformat()
    photo_url = sanitize_text(body.photo_url, 400)
    desc = sanitize_text(body.description, 1000)
    cur_status = normalize_status(row.get("status"))
    tid = row.get("tracking_id") or generate_tracking_id(complaint_id, row.get("created_at"))

    if body.evidence_type == "progress":
        existing_photos = []
        if isinstance(row.get("progress_photos"), str):
            try:
                existing_photos = json.loads(row["progress_photos"])
            except Exception:
                existing_photos = []
        existing_photos.append({"url": photo_url, "caption": desc, "uploaded_at": now_iso})
        db.execute(
            "UPDATE complaints SET progress_photos = ?, last_public_update = ?, updated_at = ? WHERE id = ?",
            (json.dumps(existing_photos), desc, now_iso, complaint_id),
        )
        db.insert(
            """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name,
               actor_role, note, is_public, event_type, department_name, evidence_url)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 'progress_updated', ?, ?)""",
            (complaint_id, row.get("incident_id"), cur_status, cur_status, user["id"], user["name"], user["role"], desc, row.get("department_name") or "", photo_url),
        )
        create_notification_once(
            user_id=row.get("citizen_id"),
            user_email=row.get("citizen_email") or "",
            title=f"{tid}: Progress Photo Added",
            message=desc,
            notif_type="progress",
            complaint_id=complaint_id,
            incident_id=row.get("incident_id"),
            event_key=f"progress_photo_{len(existing_photos)}",
        )
        tracking_hub.publish(
            event_type="evidence_uploaded",
            complaint_id=complaint_id,
            incident_id=row.get("incident_id"),
            citizen_user_id=row.get("citizen_id"),
            payload={"tracking_id": tid, "evidence_type": "progress"},
        )
        return build_tracking_detail(_fetch_authorized_complaint(complaint_id, user), user["role"])

    # Resolution evidence upload (never auto-marks Verified!)
    before_ref = row.get("image_url", "")
    b_path = str(UPLOAD_DIR / Path(before_ref).name) if before_ref.startswith("/api/media/files/") else before_ref
    a_path = str(UPLOAD_DIR / Path(photo_url).name) if photo_url.startswith("/api/media/files/") else photo_url
    verification = compare_before_after(b_path or None, a_path or None, category=row.get("category", "Roads"))

    db.insert(
        """INSERT INTO resolution_evidence (complaint_id, incident_id, before_url, after_url,
           ai_change_score, ai_visual_diff_summary, ai_status, human_verified)
           VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
        (
            complaint_id,
            row.get("incident_id"),
            before_ref,
            photo_url,
            verification["ai_change_score"],
            verification["ai_visual_diff_summary"],
            verification["ai_status"],
        ),
    )

    new_status = cur_status
    if body.mark_resolved:
        ok, err_msg = validate_transition(cur_status, "Resolved")
        if not ok:
            raise HTTPException(status_code=400, detail=err_msg)
        new_status = "Resolved"

    db.execute(
        """UPDATE complaints SET status = ?, resolution_notes = ?, resolution_submitted_at = COALESCE(resolution_submitted_at, ?),
           resolved_at = CASE WHEN ? = 'Resolved' THEN ? ELSE resolved_at END,
           last_public_update = ?, updated_at = ? WHERE id = ?""",
        (new_status, desc, now_iso, new_status, now_iso, f"Resolution evidence uploaded: {desc}", now_iso, complaint_id),
    )
    db.insert(
        """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name,
           actor_role, note, is_public, event_type, department_name, evidence_url)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 'resolution_uploaded', ?, ?)""",
        (complaint_id, row.get("incident_id"), cur_status, new_status, user["id"], user["name"], user["role"], desc, row.get("department_name") or "", photo_url),
    )
    create_notification_once(
        user_id=row.get("citizen_id"),
        user_email=row.get("citizen_email") or "",
        title=f"{tid}: Resolution Submitted",
        message=f"Resolution evidence uploaded: {desc}. Please review and confirm or reopen.",
        notif_type="resolution",
        complaint_id=complaint_id,
        incident_id=row.get("incident_id"),
        event_key=f"resolution_{new_status}_{row.get('reopen_count', 0)}",
    )
    tracking_hub.publish(
        event_type="complaint_updated",
        complaint_id=complaint_id,
        incident_id=row.get("incident_id"),
        citizen_user_id=row.get("citizen_id"),
        payload={"tracking_id": tid, "status": new_status},
    )
    return build_tracking_detail(_fetch_authorized_complaint(complaint_id, user), user["role"])


@router.get("/api/notifications/unread-count")
def unread_notification_count(user: dict = Depends(get_current_user)):
    row = db.query_one(
        """SELECT COUNT(*) AS cnt FROM notifications
           WHERE is_read = 0 AND (user_id = ? OR LOWER(user_email) = LOWER(?))""",
        (user["id"], user["email"]),
    )
    return {"unread_count": int(row["cnt"]) if row else 0}


@router.put("/api/notifications/read-all")
def mark_all_notifications_read(user: dict = Depends(get_current_user)):
    db.execute(
        "UPDATE notifications SET is_read = 1 WHERE user_id = ? OR LOWER(user_email) = LOWER(?)",
        (user["id"], user["email"]),
    )
    return {"ok": True}


@router.put("/api/notifications/{notif_id}/unread")
def mark_notification_unread(notif_id: int, user: dict = Depends(get_current_user)):
    n = db.query_one("SELECT * FROM notifications WHERE id = ?", (notif_id,))
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found.")
    if n.get("user_id") != user["id"] and n.get("user_email", "").lower() != user["email"].lower():
        raise HTTPException(status_code=403, detail="Cannot modify another user's notification.")
    db.execute("UPDATE notifications SET is_read = 0 WHERE id = ?", (notif_id,))
    return {"ok": True}
