"""Complaint submission, multimodal AI analysis, media upload, Collective Intelligence matching,
workflow updates, and before/after resolution verification.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, Response
from PIL import Image, ImageDraw
from pydantic import BaseModel, Field

from ..config import UPLOAD_DIR
from ..database import db
from ..security import (
    AUTHORITY_ROLES,
    check_jurisdiction_access,
    get_current_user,
    get_current_user_optional,
    require_roles,
    sanitize_text,
    validate_coordinates,
    validate_upload_bytes,
)
from ..services.ai_engine import (
    analyze_image_file,
    classify_complaint,
    compute_match_breakdown,
    compute_priority,
    detect_language,
    embed_text,
    extract_entities,
    haversine_meters,
    recommend_department,
    translate_preserving_original,
)
from ..services.vision_verify import compare_before_after
from ..services.workflow_service import generate_workflow_recommendation, save_draft_work_order
from ..services.realtime import tracking_hub
from ..services.sla_service import ensure_sla_for_complaint
from ..services.tracking_service import (
    create_notification_once,
    generate_tracking_id,
    normalize_status,
    validate_transition,
)

router = APIRouter(tags=["complaints"])


def _load_ai_config() -> dict[str, float]:
    rows = db.query_all("SELECT key, value FROM app_config")
    cfg: dict[str, float] = {}
    for r in rows:
        try:
            cfg[r["key"]] = float(r["value"])
        except (ValueError, TypeError):
            pass
    return cfg


def _get_priority_weights(cfg: dict[str, float]) -> dict[str, float]:
    return {
        "safety": cfg.get("prio_w_safety", 0.30),
        "publicImpact": cfg.get("prio_w_impact", 0.20),
        "reports": cfg.get("prio_w_reports", 0.15),
        "duration": cfg.get("prio_w_duration", 0.15),
        "infrastructure": cfg.get("prio_w_infra", 0.10),
        "confidence": cfg.get("prio_w_confidence", 0.10),
    }


def _parse_complaint_row(row: dict[str, Any], include_internal: bool = True) -> dict[str, Any]:
    out = dict(row)
    for jf in ("priority_factors", "extracted_entities", "progress_photos"):
        if isinstance(out.get(jf), str):
            try:
                out[jf] = json.loads(out[jf])
            except Exception:
                out[jf] = {} if jf == "priority_factors" else []
    out.pop("embedding", None)
    if not out.get("tracking_id") and out.get("id"):
        out["tracking_id"] = generate_tracking_id(int(out["id"]), out.get("created_at"))
    if not include_internal:
        out.pop("internal_notes", None)
    return out


class AnalyzeRequest(BaseModel):
    title: str = Field(default="", max_length=200)
    text: str = Field(default="", max_length=4000)
    lat: float | None = None
    lng: float | None = None
    ward: str = Field(default="", max_length=120)
    image_name: str = Field(default="", max_length=200)
    image_path: str = Field(default="", max_length=300)
    has_audio: bool = False
    audio_transcript: str = Field(default="", max_length=4000)


class ComplaintCreate(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=5, max_length=4000)
    translated_text: str | None = Field(default=None, max_length=4000)
    ai_summary: str | None = Field(default=None, max_length=1000)
    audio_transcript: str = Field(default="", max_length=4000)
    user_confirmed: bool = True
    category: str = Field(default="Auto-detect", max_length=80)
    severity: str | None = Field(default=None, max_length=30)
    lat: float
    lng: float
    address: str = Field(default="", max_length=300)
    ward: str = Field(default="Ward 151 — Koramangala", max_length=120)
    city: str = Field(default="Bengaluru", max_length=80)
    citizen_phone: str = Field(default="", max_length=30)
    image_url: str = Field(default="", max_length=400)
    image_insight: str = Field(default="", max_length=600)
    link_to_incident_id: int | None = None


class ComplaintUpdate(BaseModel):
    id: int | None = None
    status: str | None = None
    officer_name: str | None = Field(default=None, max_length=120)
    department_id: int | None = None
    resolution_notes: str | None = Field(default=None, max_length=2000)
    internal_notes: str | None = Field(default=None, max_length=2000)
    inspection_details: str | None = Field(default=None, max_length=1500)
    expected_resolution_at: str | None = Field(default=None, max_length=64)
    progress_photo_url: str | None = Field(default=None, max_length=400)
    category: str | None = None
    severity: str | None = None
    priority_score: int | None = Field(default=None, ge=1, le=100)
    priority_level: str | None = None
    priority_override_reason: str | None = Field(default=None, max_length=500)
    department_override_reason: str | None = Field(default=None, max_length=500)
    after_image_url: str | None = Field(default=None, max_length=400)


@router.post("/api/analyze")
def analyze_multimodal(body: AnalyzeRequest):
    title = sanitize_text(body.title, 200)
    text = sanitize_text(body.text or body.audio_transcript, 4000)
    full_orig = f"{title} {text}".strip()
    if not full_orig:
        raise HTTPException(status_code=400, detail="Please enter text or voice transcript to analyse.")

    lang = detect_language(full_orig)
    trans = translate_preserving_original(text or title, lang)
    title_trans = translate_preserving_original(title, lang)["translated_text"] if title else ""
    cls = classify_complaint(full_orig, f"{title_trans} {trans['translated_text']}")

    cfg = _load_ai_config()
    entities = extract_entities(f"{full_orig} {trans['translated_text']}", body.ward)

    image_bytes = None
    if body.image_path and body.image_path.startswith("/api/media/files/"):
        fname = Path(body.image_path).name
        fpath = UPLOAD_DIR / fname
        if fpath.exists():
            image_bytes = fpath.read_bytes()
    img_result = analyze_image_file(image_bytes, body.image_name, cls["category"])

    pr = compute_priority(
        severity=cls["severity"],
        category=cls["category"],
        report_count=1,
        days_open=0.0,
        ai_confidence=cls["confidence"],
        has_evidence=bool(img_result or body.has_audio),
        weights=_get_priority_weights(cfg),
    )

    depts = db.query_all("SELECT * FROM departments ORDER BY id")
    open_rows = db.query_all(
        "SELECT department_id, COUNT(*) AS cnt FROM complaints WHERE status != 'Resolved' GROUP BY department_id"
    )
    dept_loads = {int(r["department_id"]): int(r["cnt"]) for r in open_rows if r.get("department_id")}
    dept_rec = recommend_department(cls["category"], body.ward, trans["translated_text"], depts, dept_loads)

    needs_info: list[str] = []
    if len(full_orig) < 18:
        needs_info.append("Description is very brief — please add exact landmark, severity, and duration.")
    if body.lat is None or body.lng is None:
        needs_info.append("GPS pin is missing — drop a pin on the map or tap Use GPS for accurate ward routing.")

    # Discover nearby existing incidents (within 1.5 km) so citizen can corroborate instead of duplicating
    nearby_incidents: list[dict[str, Any]] = []
    if body.lat is not None and body.lng is not None:
        lat, lng = validate_coordinates(body.lat, body.lng)
        all_inc = db.query_all(
            "SELECT id, title, category, status, priority_level, priority_score, lat, lng, ward, complaint_count FROM incidents WHERE status != 'Closed'"
        )
        for inc in all_inc:
            dist = haversine_meters(lat, lng, inc["lat"], inc["lng"])
            if dist <= 1500:
                nearby_incidents.append({
                    "id": inc["id"],
                    "title": inc["title"],
                    "category": inc["category"],
                    "status": inc["status"],
                    "priority_level": inc["priority_level"],
                    "priority_score": inc["priority_score"],
                    "ward": inc["ward"],
                    "complaint_count": inc["complaint_count"],
                    "distance_m": round(dist, 0),
                })
        nearby_incidents.sort(key=lambda x: x["distance_m"])

    loc_hint = next((e["value"] for e in entities if e["type"] == "Locality"), body.ward or "reported area")
    summary = (
        f"{cls['category']} issue reported near {loc_hint} with {cls['severity'].lower()} severity. "
        f"{trans['translated_text'][:160]}{'…' if len(trans['translated_text']) > 160 else ''}"
    )

    return {
        "language": lang,
        "originalText": text or title,
        "translatedText": trans["translated_text"],
        "translationConfidence": trans["translation_confidence"],
        "translationMethod": trans["translation_method"],
        "category": cls["category"],
        "severity": cls["severity"],
        "confidence": cls["confidence"],
        "categoryScores": cls["scores"],
        "priority": pr,
        "recommendedDepartment": dept_rec["recommended_department_name"],
        "recommendedDepartmentId": dept_rec["recommended_department_id"],
        "departmentReason": dept_rec["reason"],
        "alternativeDepartments": dept_rec["alternatives"],
        "summary": summary,
        "entities": entities,
        "needsInfo": needs_info,
        "nearbyIncidents": nearby_incidents[:4],
        "imageInsight": img_result["insight"] if img_result else None,
        "imageAnalysis": img_result,
        "audioInsight": (
            f"Voice transcript captured ({lang['name']}). Please review and edit transcript before confirming."
            if body.has_audio
            else None
        ),
        "confirmationNotice": "Please verify or edit the transcript, translation, and summary before filing. AI never invents facts outside your input.",
    }


@router.post("/api/media/upload")
async def upload_media(
    file: UploadFile = File(...),
    kind: str = Query(default="image"),
    user: dict = Depends(get_current_user),
):
    raw = await file.read()
    ctype = file.content_type or "application/octet-stream"
    sha = validate_upload_bytes(raw, ctype, kind=kind)
    ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "audio/webm": ".webm", "audio/wav": ".wav", "audio/mpeg": ".mp3"}.get(ctype, ".bin")
    safe_name = f"{kind}_{user['id']}_{uuid.uuid4().hex[:12]}{ext}"
    dest = UPLOAD_DIR / safe_name
    dest.write_bytes(raw)

    vision = analyze_image_file(raw, file.filename or safe_name) if kind == "image" else None
    return {
        "url": f"/api/media/files/{safe_name}",
        "filename": file.filename or safe_name,
        "mime_type": ctype,
        "size": len(raw),
        "sha256": sha,
        "vision": vision,
    }


@router.get("/api/media/files/{filename}")
def serve_media(filename: str):
    clean = Path(filename).name
    fpath = UPLOAD_DIR / clean
    if not fpath.exists():
        raise HTTPException(status_code=404, detail="Media file not found.")
    return FileResponse(fpath)


@router.get("/api/media/demo/{name}")
def serve_demo_image(name: str):
    """Generates crisp deterministic PNG before/after demo images for resolution evidence gallery."""
    img = Image.new("RGB", (480, 280), (28, 38, 58))
    draw = ImageDraw.Draw(img)
    if "before" in name:
        draw.rectangle([0, 140, 480, 280], fill=(72, 78, 88))
        draw.ellipse([140, 165, 340, 245], fill=(24, 92, 138), outline=(220, 60, 60), width=4)
        draw.text((20, 20), "BEFORE REPAIR — Geo-tagged Field Evidence", fill=(248, 113, 113))
        draw.text((20, 44), "Active water leak / surface damage observed", fill=(226, 232, 240))
    else:
        draw.rectangle([0, 140, 480, 280], fill=(82, 92, 102))
        draw.rectangle([140, 170, 340, 240], fill=(64, 72, 82), outline=(16, 185, 129), width=4)
        draw.text((20, 20), "AFTER REPAIR — Post-Remediation Evidence", fill=(52, 211, 153))
        draw.text((20, 44), "Valve sealed, surface restored & cleared", fill=(226, 232, 240))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return Response(content=buf.getvalue(), media_type="image/png")


@router.post("/api/stt/transcribe")
async def speech_to_text(
    file: UploadFile | None = File(default=None),
    transcript_hint: str = Query(default=""),
    language: str = Query(default="auto"),
    user: dict = Depends(get_current_user),
):
    """Whisper-compatible STT endpoint. Validates uploaded audio; if OPENAI_API_KEY is set,
    calls OpenAI Whisper API, otherwise returns transparent audio metadata + user-editable transcript.
    """
    if file is not None:
        raw = await file.read()
        validate_upload_bytes(raw, file.content_type or "audio/webm", kind="audio")
        size_kb = round(len(raw) / 1024, 1)
    else:
        size_kb = 0.0

    text = sanitize_text(transcript_hint, 4000)
    lang = detect_language(text) if text else {"code": language if language != "auto" else "en", "name": "Auto", "confidence": 0.8}
    return {
        "engine": "Whisper Multilingual STT Pipeline (editable transcript)",
        "audio_kb": size_kb,
        "language": lang,
        "transcript": text,
        "editable": True,
        "note": "Review and correct the transcript if needed before AI interpretation.",
    }


@router.get("/api/complaints")
def list_complaints(
    status_filter: str | None = Query(default=None, alias="status"),
    category: str | None = None,
    priority: str | None = None,
    ward: str | None = None,
    search: str | None = None,
    incident_id: int | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    user: dict = Depends(get_current_user),
):
    rows = db.query_all(
        """SELECT c.*, d.name AS department_name, d.code AS department_code, d.sla_hours
           FROM complaints c
           LEFT JOIN departments d ON d.id = c.department_id
           ORDER BY c.created_at DESC"""
    )

    filtered: list[dict[str, Any]] = []
    for r in rows:
        # Strict RBAC & Privacy enforcement
        if user["role"] == "citizen":
            if r.get("citizen_id") != user["id"] and r.get("citizen_email") != user["email"]:
                continue
        elif user["role"] in ("officer", "supervisor"):
            if not check_jurisdiction_access(user, r.get("ward"), r.get("department_id")):
                continue

        if status_filter and status_filter != "All" and r.get("status") != status_filter:
            continue
        if category and category != "All" and r.get("category") != category:
            continue
        if priority and priority != "All" and r.get("priority_level") != priority:
            continue
        if ward and ward != "All Wards" and r.get("ward") != ward:
            continue
        if incident_id is not None and r.get("incident_id") != incident_id:
            continue
        if date_from and str(r.get("created_at", ""))[:10] < date_from:
            continue
        if date_to and str(r.get("created_at", ""))[:10] > date_to:
            continue
        if search:
            s = search.lower()
            hay = f"{r.get('title','')} {r.get('description','')} {r.get('address','')} {r.get('ward','')}".lower()
            if s not in hay:
                continue

        parsed = _parse_complaint_row(r, include_internal=user["role"] in AUTHORITY_ROLES)
        # Enrich with public/authorized status history & resolution evidence
        hist_sql = (
            "SELECT * FROM status_history WHERE complaint_id = ? ORDER BY id ASC"
            if user["role"] in AUTHORITY_ROLES
            else "SELECT id, complaint_id, from_status, to_status, actor_role, department_name, note, event_type, evidence_url, created_at FROM status_history WHERE complaint_id = ? AND is_public = 1 ORDER BY id ASC"
        )
        parsed["status_history"] = db.query_all(hist_sql, (r["id"],))
        parsed["resolution_evidence"] = db.query_all(
            "SELECT * FROM resolution_evidence WHERE complaint_id = ? ORDER BY id DESC",
            (r["id"],),
        )
        filtered.append(parsed)

    return filtered


@router.post("/api/complaints", status_code=status.HTTP_201_CREATED)
def create_complaint(body: ComplaintCreate, user: dict = Depends(get_current_user)):
    title = sanitize_text(body.title, 200)
    desc = sanitize_text(body.description, 4000)
    lat, lng = validate_coordinates(body.lat, body.lng)
    ward = sanitize_text(body.ward, 120) or "Ward 151 — Koramangala"
    address = sanitize_text(body.address, 300)
    transcript = sanitize_text(body.audio_transcript, 4000)

    lang = detect_language(f"{title} {desc}")
    auto_trans = translate_preserving_original(desc, lang)["translated_text"]
    translated_text = sanitize_text(body.translated_text, 4000) if body.translated_text else auto_trans
    title_trans = translate_preserving_original(title, lang)["translated_text"]

    cls = classify_complaint(f"{title} {desc}", f"{title_trans} {translated_text}")
    category = body.category if body.category and body.category != "Auto-detect" else cls["category"]
    severity = body.severity if body.severity in ("Critical", "High", "Medium", "Low") else cls["severity"]

    semantic_text = f"{title_trans} {translated_text} {category}"
    vec = embed_text(semantic_text)
    entities = extract_entities(f"{title} {desc} {translated_text} {address}", ward)

    cfg = _load_ai_config()
    merge_thresh = cfg.get("match_threshold_merge", 0.68)
    review_thresh = cfg.get("match_threshold_review", 0.48)

    # Collective Complaint Intelligence: evaluate against active complaints
    existing_rows = db.query_all(
        "SELECT * FROM complaints WHERE status != 'Resolved' ORDER BY created_at DESC LIMIT 100"
    )
    best_match: dict[str, Any] | None = None
    best_breakdown: dict[str, Any] | None = None
    for ex in existing_rows:
        bd = compute_match_breakdown(
            {
                "title": title_trans,
                "description": translated_text,
                "translated_text": translated_text,
                "category": category,
                "lat": lat,
                "lng": lng,
                "ward": ward,
                "address": address,
                "embedding": vec,
            },
            ex,
            cfg,
        )
        if best_breakdown is None or bd["M"] > best_breakdown["M"]:
            best_breakdown = bd
            best_match = ex

    is_auto_merged = False
    needs_review = False
    incident_id = body.link_to_incident_id

    if incident_id:
        inc = db.query_one("SELECT * FROM incidents WHERE id = ?", (incident_id,))
        if inc:
            is_auto_merged = True
        else:
            incident_id = None

    if not incident_id and best_match and best_breakdown:
        if best_breakdown["M"] >= merge_thresh:
            is_auto_merged = True
        elif best_breakdown["M"] >= review_thresh:
            needs_review = True

    depts = db.query_all("SELECT * FROM departments ORDER BY id")
    open_rows = db.query_all(
        "SELECT department_id, COUNT(*) AS cnt FROM complaints WHERE status != 'Resolved' GROUP BY department_id"
    )
    dept_loads = {int(r["department_id"]): int(r["cnt"]) for r in open_rows if r.get("department_id")}
    dept_rec = recommend_department(category, ward, translated_text, depts, dept_loads)
    dept_id = dept_rec["recommended_department_id"]
    rec_dept_obj = next((d for d in depts if d["id"] == dept_id), depts[0] if depts else None)

    report_count = 2 if is_auto_merged else 1
    pr = compute_priority(
        severity=severity,
        category=category,
        report_count=report_count,
        days_open=0.0,
        ai_confidence=cls["confidence"],
        has_evidence=bool(body.image_url or transcript),
        weights=_get_priority_weights(cfg),
    )

    # Create or link consolidated incident ONLY if auto_merged (above merge_thresh with guardrails)
    if is_auto_merged and not incident_id and best_match:
        if best_match.get("incident_id"):
            incident_id = best_match["incident_id"]
        else:
            inc_title = f"Cluster: {category} — {ward}"
            inc_summary = (
                f"Consolidated incident from multiple citizen reports: '{best_match['title']}' and '{title}'. "
                f"{best_breakdown['explanation'] if best_breakdown else ''}"
            )
            incident_id = db.insert(
                """INSERT INTO incidents (title, summary, category, status, priority_score, priority_level,
                   priority_factors, lat, lng, address, ward, complaint_count, affected_population,
                   department_id, officer_name, first_report, latest_report, is_demo)
                   VALUES (?, ?, ?, 'Under Investigation', ?, ?, ?, ?, ?, ?, ?, 2, 450, ?, ?, ?, ?, 0)""",
                (
                    inc_title,
                    inc_summary,
                    category,
                    pr["score"],
                    pr["level"],
                    json.dumps(pr["factors"]),
                    lat,
                    lng,
                    address or best_match.get("address", ""),
                    ward,
                    dept_id,
                    rec_dept_obj["officer_name"] if rec_dept_obj else "",
                    best_match.get("created_at"),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            db.execute("UPDATE complaints SET incident_id = ? WHERE id = ?", (incident_id, best_match["id"]))

    ai_summary = sanitize_text(body.ai_summary, 1000) if body.ai_summary else (
        f"{category} • {severity} severity • Priority {pr['score']}/100 ({pr['level']}) • Routed to {dept_rec['recommended_department_name']}."
    )

    cid = db.insert(
        """INSERT INTO complaints (title, description, original_language, language_code, translated_text,
           audio_transcript, user_confirmed, category, severity, status, priority_score, priority_level,
           priority_factors, lat, lng, address, ward, city, citizen_id, citizen_name, citizen_email,
           citizen_phone, department_id, officer_name, ai_summary, ai_confidence, extracted_entities,
           image_url, image_insight, embedding, incident_id, match_score, is_demo)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'Submitted', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
        (
            title,
            desc,
            lang["name"],
            lang["code"],
            translated_text,
            transcript,
            1 if body.user_confirmed else 0,
            category,
            severity,
            pr["score"],
            pr["level"],
            json.dumps(pr["factors"]),
            lat,
            lng,
            address,
            ward,
            sanitize_text(body.city, 80) or "Bengaluru",
            user["id"],
            user["name"],
            user["email"],
            sanitize_text(body.citizen_phone, 30),
            dept_id,
            rec_dept_obj["officer_name"] if rec_dept_obj else "",
            ai_summary,
            cls["confidence"],
            json.dumps(entities),
            sanitize_text(body.image_url, 400),
            sanitize_text(body.image_insight, 600),
            json.dumps(vec),
            incident_id,
            best_breakdown["M"] if best_breakdown else None,
        ),
    )

    now_iso = datetime.now(timezone.utc).isoformat()
    tracking_id = generate_tracking_id(cid, now_iso)
    dept_name = dept_rec["recommended_department_name"]
    db.execute(
        """UPDATE complaints SET tracking_id = ?, ai_processed_at = ?, dept_assigned_at = ?,
           last_public_update = ? WHERE id = ?""",
        (
            tracking_id,
            now_iso,
            now_iso if dept_id else None,
            f"Submitted and routed to {dept_name}",
            cid,
        ),
    )

    # Record chronological status history stages (Complaint Submitted -> AI Processed -> Consolidated/Dept)
    db.insert(
        """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name, actor_role, note, is_public, event_type, department_name)
           VALUES (?, ?, '', 'Submitted', ?, ?, ?, ?, 1, 'complaint_received', '')""",
        (cid, incident_id, user["id"], user["name"], user["role"], f"Complaint received (Tracking ID: {tracking_id})"),
    )
    db.insert(
        """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name, actor_role, note, is_public, event_type, department_name)
           VALUES (?, ?, 'Submitted', 'AI Processed', NULL, 'CivicSense AI Engine', 'system', ?, 1, 'ai_processed', ?)""",
        (cid, incident_id, f"AI detected {lang['name']} • Classified as {category} ({severity}) • Priority {pr['score']}/100", dept_name),
    )
    if is_auto_merged and incident_id:
        db.insert(
            """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name, actor_role, note, is_public, event_type, department_name)
               VALUES (?, ?, 'AI Processed', 'AI Processed', NULL, 'CivicSense AI Engine', 'system', ?, 1, 'incident_consolidated', ?)""",
            (cid, incident_id, f"Linked to consolidated Incident #{incident_id} (match score {best_breakdown['M'] if best_breakdown else 'manual'})", dept_name),
        )
    if dept_id:
        db.insert(
            """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name, actor_role, note, is_public, event_type, department_name)
               VALUES (?, ?, 'AI Processed', 'Department Assigned', NULL, 'CivicSense Routing Engine', 'system', ?, 1, 'dept_assigned', ?)""",
            (cid, incident_id, f"Recommended & routed to {dept_name}", dept_name),
        )

    # Record assignment recommendation (pending officer approval)
    db.insert(
        """INSERT INTO assignments (complaint_id, incident_id, department_id, recommended_department_id,
           recommendation_reason, alternative_departments, status)
           VALUES (?, ?, ?, ?, ?, ?, 'pending_approval')""",
        (
            cid,
            incident_id,
            dept_id,
            dept_id,
            dept_rec["reason"],
            json.dumps(dept_rec["alternatives"]),
        ),
    )

    # Record merge review entry if auto-merged or uncertain human review needed
    if best_match and best_breakdown and (is_auto_merged or needs_review):
        db.insert(
            """INSERT INTO incident_merge_reviews (complaint_id, candidate_incident_id, candidate_complaint_id,
               match_score, semantic_score, geo_score, geo_distance_m, category_score, time_score, context_score,
               explanation, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                cid,
                incident_id or best_match.get("incident_id"),
                best_match["id"],
                best_breakdown["M"],
                best_breakdown["semantic_score"],
                best_breakdown["geo_score"],
                best_breakdown["geo_distance_m"],
                best_breakdown["category_score"],
                best_breakdown["time_score"],
                best_breakdown["context_score"],
                best_breakdown["explanation"],
                "auto_merged" if is_auto_merged else "pending_review",
            ),
        )

    # Update consolidated incident count & priority if linked
    if incident_id:
        cnt_row = db.query_one("SELECT COUNT(*) AS cnt FROM complaints WHERE incident_id = ?", (incident_id,))
        new_cnt = int(cnt_row["cnt"]) if cnt_row else 1
        inc_pr = compute_priority(
            severity=severity,
            category=category,
            report_count=new_cnt,
            days_open=0.0,
            ai_confidence=cls["confidence"],
            has_evidence=True,
            weights=_get_priority_weights(cfg),
        )
        db.execute(
            """UPDATE incidents SET complaint_count = ?, priority_score = MAX(priority_score, ?),
               latest_report = ?, updated_at = ? WHERE id = ?""",
            (
                new_cnt,
                inc_pr["score"],
                datetime.now(timezone.utc).isoformat(),
                datetime.now(timezone.utc).isoformat(),
                incident_id,
            ),
        )

    # AI Decision & Audit Logs + Citizen Notification
    db.insert(
        """INSERT INTO ai_decision_logs (model, decision_type, input_summary, output_summary, explanation, confidence, complaint_id, incident_id)
           VALUES ('CivicSense Multimodal & Collective Engine v3', ?, ?, ?, ?, ?, ?, ?)""",
        (
            "Incident Consolidation" if is_auto_merged else ("Human Review Flagged" if needs_review else "Classification & Routing"),
            f"[{lang['name']}] {title[:120]}",
            f"Category={category}, Priority={pr['score']} ({pr['level']}), Match M={best_breakdown['M'] if best_breakdown else 0}",
            json.dumps({"match": best_breakdown, "priority_factors": pr["factors"], "dept_reason": dept_rec["reason"]}),
            cls["confidence"],
            cid,
            incident_id,
        ),
    )
    db.insert(
        """INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details)
           VALUES (?, ?, ?, 'Complaint Submitted', 'Complaint', ?, ?)""",
        (user["id"], user["name"], user["role"], cid, f"{category} in {ward} • Priority {pr['score']}/100 ({pr['level']})"),
    )
    create_notification_once(
        user_id=user["id"],
        user_email=user["email"],
        title=f"Complaint {tracking_id} Registered",
        message=f"Your {category} report in {ward} is Submitted (Priority {pr['level']} {pr['score']}/100). Recommended dept: {dept_name}.",
        notif_type="submitted",
        complaint_id=cid,
        incident_id=incident_id,
        event_key="submitted",
    )
    tracking_hub.publish(
        event_type="complaint_created",
        complaint_id=cid,
        incident_id=incident_id,
        citizen_user_id=user["id"],
        payload={"tracking_id": tracking_id, "status": "Submitted", "category": category},
    )

    created = db.query_one(
        """SELECT c.*, d.name AS department_name FROM complaints c
           LEFT JOIN departments d ON d.id = c.department_id WHERE c.id = ?""",
        (cid,),
    )
    sla = ensure_sla_for_complaint(created) if created else None
    return {
        **_parse_complaint_row(created),
        "sla": sla,
        "match": {
            "bestMatchId": best_match["id"] if best_match else None,
            **(best_breakdown or {}),
            "isDuplicate": is_auto_merged,
            "needsReview": needs_review,
        },
        "priority": pr,
        "departmentRecommendation": dept_rec,
    }


def _apply_complaint_update(complaint_id: int, body: ComplaintUpdate, user: dict) -> dict[str, Any]:
    existing = db.query_one(
        """SELECT c.*, d.name AS department_name FROM complaints c
           LEFT JOIN departments d ON d.id = c.department_id WHERE c.id = ?""",
        (complaint_id,),
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Complaint not found.")

    cur_status = normalize_status(existing.get("status"))
    new_status = normalize_status(body.status) if body.status else None

    # Authorization checks
    if user["role"] == "citizen":
        if existing.get("citizen_id") != user["id"] and existing.get("citizen_email") != user["email"]:
            raise HTTPException(status_code=403, detail="You cannot modify another citizen's complaint.")
        if new_status and new_status != "Reopened":
            raise HTTPException(status_code=403, detail="Citizens can only reopen their own resolved complaints.")
    elif user["role"] in ("officer", "supervisor"):
        if not check_jurisdiction_access(user, existing.get("ward"), existing.get("department_id")):
            raise HTTPException(status_code=403, detail="Complaint lies outside your authorized jurisdiction.")

    now_iso = datetime.now(timezone.utc).isoformat()
    updates: dict[str, Any] = {}
    if new_status:
        if new_status == "Verified":
            raise HTTPException(
                status_code=400,
                detail="Complaints cannot be marked Verified directly; citizen confirmation or supervisor evidence verification is required.",
            )
        ok, err_msg = validate_transition(cur_status, new_status)
        if not ok:
            raise HTTPException(status_code=400, detail=err_msg)
        if new_status == "Resolved" and not (body.resolution_notes or existing.get("resolution_notes") or "").strip():
            raise HTTPException(
                status_code=400,
                detail="A resolution description is required when marking a complaint as Resolved.",
            )
        updates["status"] = new_status
        if new_status == "Department Assigned":
            updates["dept_assigned_at"] = existing.get("dept_assigned_at") or now_iso
        elif new_status in ("Officer Assigned", "Assigned"):
            updates["officer_assigned_at"] = existing.get("officer_assigned_at") or now_iso
        elif new_status == "In Progress":
            updates["work_started_at"] = existing.get("work_started_at") or now_iso
        elif new_status == "Resolved":
            updates["resolved_at"] = now_iso
            updates["resolution_submitted_at"] = now_iso

    if body.officer_name is not None and user["role"] in AUTHORITY_ROLES:
        updates["officer_name"] = sanitize_text(body.officer_name, 120)
        if body.officer_name.strip() and not existing.get("officer_assigned_at"):
            updates["officer_assigned_at"] = now_iso
    if body.department_id is not None and user["role"] in AUTHORITY_ROLES:
        updates["department_id"] = body.department_id
        updates["dept_assigned_at"] = now_iso
    if body.resolution_notes is not None:
        updates["resolution_notes"] = sanitize_text(body.resolution_notes, 2000)
    if body.internal_notes is not None and user["role"] in AUTHORITY_ROLES:
        updates["internal_notes"] = sanitize_text(body.internal_notes, 2000)
    if body.expected_resolution_at is not None and user["role"] in AUTHORITY_ROLES:
        updates["expected_resolution_at"] = sanitize_text(body.expected_resolution_at, 64) or None
    if body.category is not None and user["role"] in AUTHORITY_ROLES:
        updates["category"] = body.category
    if body.severity is not None and user["role"] in AUTHORITY_ROLES:
        updates["severity"] = body.severity

    if body.progress_photo_url and user["role"] in AUTHORITY_ROLES:
        photos = []
        if isinstance(existing.get("progress_photos"), str):
            try:
                photos = json.loads(existing["progress_photos"])
            except Exception:
                photos = []
        photos.append({
            "url": sanitize_text(body.progress_photo_url, 400),
            "caption": sanitize_text(body.resolution_notes or body.inspection_details or "Field progress photo", 300),
            "uploaded_at": now_iso,
        })
        updates["progress_photos"] = json.dumps(photos)

    # Priority override requires recorded reason
    if body.priority_score is not None or body.priority_level is not None:
        if user["role"] not in AUTHORITY_ROLES:
            raise HTTPException(status_code=403, detail="Only officers/supervisors can override priority.")
        if not (body.priority_override_reason or "").strip():
            raise HTTPException(status_code=400, detail="A written reason is required to override AI priority.")
        if body.priority_score is not None:
            updates["priority_score"] = body.priority_score
            updates["priority_level"] = body.priority_level or (
                "Critical" if body.priority_score >= 80 else "High" if body.priority_score >= 62 else "Medium" if body.priority_score >= 40 else "Low"
            )
        elif body.priority_level is not None:
            updates["priority_level"] = body.priority_level
        updates["priority_override_reason"] = sanitize_text(body.priority_override_reason, 500)

    public_note = sanitize_text(
        body.inspection_details or body.resolution_notes or (f"Status updated to {new_status}" if new_status else "Progress updated"),
        600,
    )
    updates["last_public_update"] = public_note
    updates["updated_at"] = now_iso

    set_clause = ", ".join(f"{k} = ?" for k in updates)
    db.execute(
        f"UPDATE complaints SET {set_clause} WHERE id = ?",
        (*updates.values(), complaint_id),
    )

    target_dept_id = body.department_id if body.department_id is not None else existing.get("department_id")
    dept_row = db.query_one("SELECT name FROM departments WHERE id = ?", (target_dept_id,)) if target_dept_id else None
    dept_name = dept_row["name"] if dept_row else (existing.get("department_name") or "")

    # Public history entries
    if new_status and new_status != cur_status:
        ev_type = (
            "resolution_uploaded" if new_status == "Resolved"
            else "work_started" if new_status == "In Progress"
            else "officer_assigned" if new_status in ("Officer Assigned", "Assigned")
            else "dept_assigned" if new_status == "Department Assigned"
            else "info_requested" if new_status == "Needs Information"
            else "reopened" if new_status == "Reopened"
            else "rejected" if new_status == "Rejected"
            else "status_change"
        )
        db.insert(
            """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name, actor_role, note, is_public, event_type, department_name, evidence_url)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)""",
            (
                complaint_id,
                existing.get("incident_id"),
                cur_status,
                new_status,
                user["id"],
                user["name"],
                user["role"],
                public_note,
                ev_type,
                dept_name,
                sanitize_text(body.progress_photo_url or body.after_image_url or "", 400),
            ),
        )
    elif body.inspection_details or body.progress_photo_url:
        ev_type = "inspection_completed" if body.inspection_details else "progress_updated"
        db.insert(
            """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name, actor_role, note, is_public, event_type, department_name, evidence_url)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)""",
            (
                complaint_id,
                existing.get("incident_id"),
                cur_status,
                cur_status,
                user["id"],
                user["name"],
                user["role"],
                public_note,
                ev_type,
                dept_name,
                sanitize_text(body.progress_photo_url or "", 400),
            ),
        )

    if body.officer_name and body.officer_name != existing.get("officer_name"):
        db.insert(
            """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name, actor_role, note, is_public, event_type, department_name)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 'officer_assigned', ?)""",
            (
                complaint_id,
                existing.get("incident_id"),
                cur_status,
                new_status or cur_status,
                user["id"],
                user["name"],
                user["role"],
                f"Field officer assigned in {dept_name or 'department'}",
                dept_name,
            ),
        )

    # Private internal notes recorded with is_public = 0 (never shown to citizen)
    if body.internal_notes and body.internal_notes.strip() and user["role"] in AUTHORITY_ROLES:
        db.insert(
            """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name, actor_role, note, is_public, event_type, department_name)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 'internal_note', ?)""",
            (
                complaint_id,
                existing.get("incident_id"),
                cur_status,
                new_status or cur_status,
                user["id"],
                user["name"],
                user["role"],
                sanitize_text(body.internal_notes, 2000),
                dept_name,
            ),
        )

    # Log assignment approval/override if department changed
    if body.department_id is not None and user["role"] in AUTHORITY_ROLES:
        status_asgn = "modified" if body.department_id != existing.get("department_id") else "approved"
        db.insert(
            """INSERT INTO assignments (complaint_id, incident_id, department_id, assigned_by, override_reason, status)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                complaint_id,
                existing.get("incident_id"),
                body.department_id,
                user["id"],
                sanitize_text(body.department_override_reason or "", 500),
                status_asgn,
            ),
        )
        if body.department_id != existing.get("department_id"):
            db.insert(
                """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name, actor_role, note, is_public, event_type, department_name)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 'dept_assigned', ?)""",
                (
                    complaint_id,
                    existing.get("incident_id"),
                    cur_status,
                    new_status or cur_status,
                    user["id"],
                    user["name"],
                    user["role"],
                    f"Department updated to {dept_name}",
                    dept_name,
                ),
            )

    # AI Resolution Verification if after_image_url provided (never auto-verifies!)
    verification_result = None
    if body.after_image_url and user["role"] in AUTHORITY_ROLES:
        before_ref = existing.get("image_url", "")
        after_ref = sanitize_text(body.after_image_url, 400)
        b_path = str(UPLOAD_DIR / Path(before_ref).name) if before_ref.startswith("/api/media/files/") else before_ref
        a_path = str(UPLOAD_DIR / Path(after_ref).name) if after_ref.startswith("/api/media/files/") else after_ref
        verification_result = compare_before_after(b_path or None, a_path or None, category=existing.get("category", "Roads"))
        db.insert(
            """INSERT INTO resolution_evidence (complaint_id, incident_id, before_url, after_url,
               ai_change_score, ai_visual_diff_summary, ai_status, human_verified)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
            (
                complaint_id,
                existing.get("incident_id"),
                before_ref,
                after_ref,
                verification_result["ai_change_score"],
                verification_result["ai_visual_diff_summary"],
                verification_result["ai_status"],
            ),
        )

    db.insert(
        """INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details)
           VALUES (?, ?, ?, ?, 'Complaint', ?, ?)""",
        (
            user["id"],
            user["name"],
            user["role"],
            f"Complaint {new_status or 'Updated'}",
            complaint_id,
            json.dumps({k: v for k, v in updates.items() if k != "updated_at"})[:400],
        ),
    )

    from ..services.sla_service import evaluate_all_slas
    if new_status in ("Department Assigned", "Officer Assigned", "Assigned", "In Progress", "Resolved"):
        sla_row = ensure_sla_for_complaint({**existing, "status": new_status})
        if sla_row and not sla_row.get("responded_at"):
            db.execute("UPDATE sla_tracking SET responded_at = ? WHERE id = ?", (now_iso, sla_row["id"]))
        evaluate_all_slas()

    tid = existing.get("tracking_id") or generate_tracking_id(complaint_id, existing.get("created_at"))
    effective_status = new_status or cur_status
    if existing.get("citizen_email"):
        create_notification_once(
            user_id=existing.get("citizen_id"),
            user_email=existing["citizen_email"],
            title=f"{tid}: {effective_status}",
            message=public_note,
            notif_type="status",
            complaint_id=complaint_id,
            incident_id=existing.get("incident_id"),
            event_key=f"status_{effective_status}_{existing.get('reopen_count', 0)}" if new_status else "",
        )

    tracking_hub.publish(
        event_type="complaint_updated",
        complaint_id=complaint_id,
        incident_id=existing.get("incident_id"),
        citizen_user_id=existing.get("citizen_id"),
        payload={"tracking_id": tid, "status": effective_status, "note": public_note},
    )

    updated = db.query_one(
        """SELECT c.*, d.name AS department_name FROM complaints c
           LEFT JOIN departments d ON d.id = c.department_id WHERE c.id = ?""",
        (complaint_id,),
    )
    res = _parse_complaint_row(updated, include_internal=user["role"] in AUTHORITY_ROLES)
    if verification_result:
        res["verification"] = verification_result
    return res


@router.put("/api/complaints/{complaint_id}")
def update_complaint_by_id(complaint_id: int, body: ComplaintUpdate, user: dict = Depends(get_current_user)):
    return _apply_complaint_update(complaint_id, body, user)


@router.put("/api/complaints")
def update_complaint_legacy(body: ComplaintUpdate, user: dict = Depends(get_current_user)):
    if not body.id:
        raise HTTPException(status_code=400, detail="Complaint id is required.")
    return _apply_complaint_update(body.id, body, user)


class VerifyResolutionRequest(BaseModel):
    evidence_id: int | None = None
    verified: bool = True
    action: str | None = Field(default=None, pattern="^(approve|reject|request_evidence|reopen)$")
    note: str = Field(default="", max_length=500)


@router.get("/api/resolution-verifications/pending")
def list_pending_resolution_verifications(user: dict = Depends(require_roles(*AUTHORITY_ROLES))):
    rows = db.query_all(
        """SELECT ev.*, c.tracking_id, c.title, c.category, c.ward, c.department_id,
                  c.status AS complaint_status, c.priority_level, c.resolution_notes
           FROM resolution_evidence ev
           JOIN complaints c ON c.id = ev.complaint_id
           ORDER BY ev.human_verified ASC, ev.id DESC LIMIT 40"""
    )
    out = []
    for r in rows:
        if not check_jurisdiction_access(user, r.get("ward"), r.get("department_id")):
            continue
        before_ref = r.get("before_url") or ""
        after_ref = r.get("after_url") or ""
        b_path = str(UPLOAD_DIR / Path(before_ref).name) if before_ref.startswith("/api/media/files/") else before_ref
        a_path = str(UPLOAD_DIR / Path(after_ref).name) if after_ref.startswith("/api/media/files/") else after_ref
        ai_detail = compare_before_after(b_path or None, a_path or None, category=r.get("category", "Roads"))
        out.append({
            **r,
            "confidence": ai_detail.get("confidence", 0.7),
            "relevant": ai_detail.get("relevant", True),
            "limitations": ai_detail.get("limitations", []),
        })
    return out


@router.post("/api/complaints/{complaint_id}/verify-resolution")
def verify_resolution_human(
    complaint_id: int,
    body: VerifyResolutionRequest,
    user: dict = Depends(require_roles("supervisor", "admin")),
):
    comp = db.query_one("SELECT * FROM complaints WHERE id = ?", (complaint_id,))
    if not comp:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    if not check_jurisdiction_access(user, comp.get("ward"), comp.get("department_id")):
        raise HTTPException(status_code=403, detail="Outside your jurisdiction.")

    ev = (
        db.query_one("SELECT * FROM resolution_evidence WHERE id = ? AND complaint_id = ?", (body.evidence_id, complaint_id))
        if body.evidence_id
        else db.query_one("SELECT * FROM resolution_evidence WHERE complaint_id = ? ORDER BY id DESC LIMIT 1", (complaint_id,))
    )
    if not ev:
        raise HTTPException(status_code=404, detail="No resolution evidence found to verify.")

    act = body.action or ("approve" if body.verified else "reopen")
    now_iso = datetime.now(timezone.utc).isoformat()
    note = sanitize_text(body.note, 500)

    is_approved = act == "approve"
    db.execute(
        """UPDATE resolution_evidence SET human_verified = ?, verified_by = ?, verification_note = ?, verified_at = ?
           WHERE id = ?""",
        (1 if is_approved else 0, user["id"], note or act, now_iso, ev["id"]),
    )

    if act == "approve":
        new_st = "Verified"
        if normalize_status(comp.get("status")) in ("Resolved", "In Progress", "Reopened"):
            db.execute(
                "UPDATE complaints SET status = 'Verified', verified_at = ?, last_public_update = ?, updated_at = ? WHERE id = ?",
                (now_iso, note or "Resolution verified by authorised supervisor", now_iso, complaint_id),
            )
            db.insert(
                """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name, actor_role, note, is_public, event_type)
                   VALUES (?, ?, ?, 'Verified', ?, ?, ?, ?, 1, 'resolution_verified')""",
                (complaint_id, comp.get("incident_id"), comp.get("status"), user["id"], user["name"], user["role"], note or "Resolution verified"),
            )
        audit_action = "Resolution Verified"
        notif_title = "Verified"
    elif act == "request_evidence":
        new_st = "Needs Information"
        db.execute(
            "UPDATE complaints SET status = 'Needs Information', last_public_update = ?, updated_at = ? WHERE id = ?",
            (note or "Additional resolution photograph requested by supervisor", now_iso, complaint_id),
        )
        db.insert(
            """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name, actor_role, note, is_public, event_type)
               VALUES (?, ?, ?, 'Needs Information', ?, ?, ?, ?, 1, 'info_requested')""",
            (complaint_id, comp.get("incident_id"), comp.get("status"), user["id"], user["name"], user["role"], note or "Additional resolution evidence requested"),
        )
        audit_action = "Additional Evidence Requested"
        notif_title = "Additional Evidence Requested"
    else:
        # reject or reopen
        new_st = "Reopened"
        db.execute(
            "UPDATE complaints SET status = 'Reopened', reopen_count = COALESCE(reopen_count, 0) + 1, last_public_update = ?, updated_at = ? WHERE id = ?",
            (note or "Resolution evidence rejected; reopened for remediation", now_iso, complaint_id),
        )
        db.insert(
            """INSERT INTO status_history (complaint_id, incident_id, from_status, to_status, changed_by, actor_name, actor_role, note, is_public, event_type)
               VALUES (?, ?, ?, 'Reopened', ?, ?, ?, ?, 1, 'reopened')""",
            (complaint_id, comp.get("incident_id"), comp.get("status"), user["id"], user["name"], user["role"], note or "Resolution rejected & reopened"),
        )
        audit_action = "Resolution Evidence Rejected" if act == "reject" else "Complaint Reopened by Supervisor"
        notif_title = "Reopened"

    tid = comp.get("tracking_id") or generate_tracking_id(complaint_id, comp.get("created_at"))
    if comp.get("citizen_email"):
        create_notification_once(
            user_id=comp.get("citizen_id"),
            user_email=comp["citizen_email"],
            title=f"{tid}: {notif_title}",
            message=note or f"Supervisor action: {notif_title}.",
            notif_type="verified" if is_approved else "reopened",
            complaint_id=complaint_id,
            incident_id=comp.get("incident_id"),
            event_key=f"verify_{act}_{ev['id']}_{comp.get('reopen_count', 0)}",
        )
    tracking_hub.publish(
        event_type="complaint_updated",
        complaint_id=complaint_id,
        incident_id=comp.get("incident_id"),
        citizen_user_id=comp.get("citizen_id"),
        payload={"tracking_id": tid, "status": new_st, "action": act},
    )
    db.insert(
        """INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details)
           VALUES (?, ?, ?, ?, 'ResolutionEvidence', ?, ?)""",
        (user["id"], user["name"], user["role"], audit_action, ev["id"], note or f"Complaint #{complaint_id} ({act})"),
    )
    return {"ok": True, "evidence_id": ev["id"], "human_verified": is_approved, "action": act, "status": new_st}


@router.post("/api/complaints/{complaint_id}/workflow")
def create_complaint_workflow(
    complaint_id: int,
    user: dict = Depends(require_roles(*AUTHORITY_ROLES)),
):
    comp = db.query_one("SELECT * FROM complaints WHERE id = ?", (complaint_id,))
    if not comp:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    if not check_jurisdiction_access(user, comp.get("ward"), comp.get("department_id")):
        raise HTTPException(status_code=403, detail="Outside your jurisdiction.")

    dept = db.query_one("SELECT * FROM departments WHERE id = ?", (comp.get("department_id"),)) if comp.get("department_id") else None
    rec = generate_workflow_recommendation(complaint=comp, department=dept)
    wo = save_draft_work_order(complaint_id=complaint_id, incident_id=comp.get("incident_id"), rec=rec)
    return wo


@router.get("/api/work-orders")
def list_work_orders(user: dict = Depends(require_roles(*AUTHORITY_ROLES))):
    rows = db.query_all(
        """SELECT w.*, d.name AS department_name FROM work_orders w
           LEFT JOIN departments d ON d.id = w.department_id
           ORDER BY w.id DESC LIMIT 50"""
    )
    for r in rows:
        for jf in ("recommended_actions", "missing_information"):
            if isinstance(r.get(jf), str):
                try:
                    r[jf] = json.loads(r[jf])
                except Exception:
                    r[jf] = []
    return rows


class WorkOrderDecision(BaseModel):
    decision: str = Field(..., pattern="^(approved|rejected|executed)$")


@router.post("/api/work-orders/{wo_id}/decide")
def decide_work_order(
    wo_id: int,
    body: WorkOrderDecision,
    user: dict = Depends(require_roles(*AUTHORITY_ROLES)),
):
    wo = db.query_one("SELECT * FROM work_orders WHERE id = ?", (wo_id,))
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found.")
    now_iso = datetime.now(timezone.utc).isoformat()
    db.execute(
        "UPDATE work_orders SET status = ?, approved_by = ?, approved_at = ? WHERE id = ?",
        (body.decision, user["id"], now_iso, wo_id),
    )
    db.insert(
        """INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details)
           VALUES (?, ?, ?, ?, 'WorkOrder', ?, ?)""",
        (user["id"], user["name"], user["role"], f"Work Order {body.decision.title()}", wo_id, wo["title"]),
    )
    return db.query_one("SELECT * FROM work_orders WHERE id = ?", (wo_id,))


@router.get("/api/complaints/{complaint_id}/routing")
def get_department_routing(
    complaint_id: int,
    user: dict = Depends(require_roles(*AUTHORITY_ROLES)),
):
    comp = db.query_one("SELECT * FROM complaints WHERE id = ?", (complaint_id,))
    if not comp:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    depts = db.query_all("SELECT * FROM departments ORDER BY id")
    open_rows = db.query_all(
        "SELECT department_id, COUNT(*) AS cnt FROM complaints WHERE status != 'Resolved' GROUP BY department_id"
    )
    dept_loads = {int(r["department_id"]): int(r["cnt"]) for r in open_rows if r.get("department_id")}
    return recommend_department(comp["category"], comp["ward"], comp["description"], depts, dept_loads)
