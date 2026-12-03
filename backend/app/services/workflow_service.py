"""Intelligent Workflow Recommendations & Draft Work Order Generator (Human-Approval Gated)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from ..database import db


def generate_workflow_recommendation(
    *,
    complaint: dict[str, Any] | None = None,
    incident: dict[str, Any] | None = None,
    department: dict[str, Any] | None = None,
) -> dict[str, Any]:
    target = incident or complaint or {}
    category = target.get("category", "Roads")
    ward = target.get("ward", "Unspecified Ward")
    address = target.get("address", "")
    priority_level = target.get("priority_level", "Medium")
    priority_score = target.get("priority_score", 50)
    sla_hours = int(department.get("sla_hours", 48)) if department else 48
    dept_name = department.get("name", "Assigned Civic Department") if department else "Assigned Civic Department"

    missing_info: list[str] = []
    if not address or len(address.strip()) < 6:
        missing_info.append("Exact street landmark or pole/door number missing")
    if complaint and not complaint.get("image_url"):
        missing_info.append("Before-repair site photograph not attached by citizen")
    if complaint and not complaint.get("citizen_phone"):
        missing_info.append("Citizen callback phone number unavailable for field crew")
    if not target.get("lat") or not target.get("lng"):
        missing_info.append("Verified GPS coordinates missing")

    actions_map = {
        "Potholes": [
            "1. Deploy safety cones/barricades around crater if depth > 10 cm",
            "2. Pump out standing rainwater and dry pothole cavity",
            "3. Apply cold-mix/hot-mix asphalt patch and compact",
            "4. Capture geo-tagged AFTER photograph for AI + supervisor verification",
        ],
        "Drainage": [
            "1. Inspect nearest storm-water inlet & silt trap for plastic/debris blockage",
            "2. Dispatch jetting/desilting crew and clear downstream line",
            "3. Disinfect surrounding footpath if sewage contamination present",
            "4. Capture geo-tagged AFTER photograph and monitor next rainfall window",
        ],
        "Electricity": [
            "1. Isolate feeder section & establish 5m public safety perimeter",
            "2. Perform thermographic check on transformer/feeder pillar lugs",
            "3. Replace burnt fuse/insulator and restore balanced voltage",
            "4. Record lineman sign-off and upload AFTER verification photo",
        ],
        "Water Supply": [
            "1. Locate isolation valve and arrest active potable water loss",
            "2. Excavate joint, replace damaged gasket/collar, pressure-test line",
            "3. Conduct residual chlorine check before reopening supply",
            "4. Backfill trench safely and upload AFTER evidence",
        ],
    }
    recommended_actions = actions_map.get(
        category,
        [
            f"1. Dispatch {dept_name} inspection team to {ward}",
            "2. Document field condition & confirm asset ID",
            "3. Execute standard SOP remediation within SLA",
            "4. Upload AFTER resolution photo for mandatory human sign-off",
        ],
    )

    crew = {
        "Critical": "Rapid-Response Emergency Crew (3–4 technicians + supervisor)",
        "High": "Standard Field Repair Crew (2–3 technicians)",
        "Medium": "Scheduled Ward Maintenance Unit (2 technicians)",
        "Low": "Routine Upkeep Crew (1–2 technicians)",
    }.get(priority_level, "Standard Field Crew")

    deadline_dt = datetime.now(timezone.utc) + timedelta(hours=sla_hours if priority_level != "Critical" else min(12, sla_hours))
    title = f"Draft Work Order: {category} remediation — {ward}"
    draft_text = (
        f"DRAFT WORK ORDER (REQUIRES HUMAN OFFICER APPROVAL)\n"
        f"Department: {dept_name}\n"
        f"Location: {address or 'Pin coordinates'} ({ward})\n"
        f"Priority: {priority_level} ({priority_score}/100) | SLA Target: {deadline_dt.strftime('%Y-%m-%d %H:%M UTC')}\n"
        f"Estimated Crew: {crew}\n\n"
        f"Recommended Execution Steps:\n" + "\n".join(recommended_actions)
        + (f"\n\nMissing Information to Clarify:\n- " + "\n- ".join(missing_info) if missing_info else "")
    )

    return {
        "title": title,
        "department_id": department.get("id") if department else None,
        "department_name": dept_name,
        "recommended_actions": recommended_actions,
        "missing_information": missing_info,
        "estimated_crew": crew,
        "sla_deadline": deadline_dt.isoformat(),
        "draft_text": draft_text,
        "status": "draft_pending_approval",
    }


def save_draft_work_order(
    *,
    complaint_id: int | None,
    incident_id: int | None,
    rec: dict[str, Any],
) -> dict[str, Any]:
    wo_id = db.insert(
        """INSERT INTO work_orders (incident_id, complaint_id, title, department_id, recommended_actions,
           missing_information, draft_text, estimated_crew, sla_deadline, status)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft_pending_approval')""",
        (
            incident_id,
            complaint_id,
            rec["title"],
            rec.get("department_id"),
            json.dumps(rec["recommended_actions"]),
            json.dumps(rec["missing_information"]),
            rec["draft_text"],
            rec["estimated_crew"],
            rec["sla_deadline"],
        ),
    )
    row = db.query_one("SELECT * FROM work_orders WHERE id = ?", (wo_id,))
    return row or {"id": wo_id, **rec}
