"""Analytics, Geospatial Intelligence, Predictive ML, Civic Digital Twin, CSV Export, and Copilot."""
from __future__ import annotations

import csv
import io
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..database import db
from ..security import AUTHORITY_ROLES, check_jurisdiction_access, get_current_user_optional, require_roles, sanitize_text
from ..services.copilot_service import answer_copilot_query
from ..services.predictive_engine import run_predictive_analytics

router = APIRouter(tags=["intelligence"])


def _parse_dt(val: str | None) -> datetime:
    if not val:
        return datetime.now(timezone.utc)
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return datetime.now(timezone.utc)


def _filtered_scope(
    user: dict[str, Any] | None,
    ward: str | None = None,
    category: str | None = None,
    priority: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    department_id: int | None = None,
    data_mode: str = "all",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    complaints = db.query_all(
        """SELECT c.*, d.name AS department_name, d.code AS department_code
           FROM complaints c LEFT JOIN departments d ON d.id = c.department_id
           ORDER BY c.created_at DESC"""
    )
    incidents = db.query_all(
        """SELECT i.*, d.name AS department_name, d.code AS department_code
           FROM incidents i LEFT JOIN departments d ON d.id = i.department_id
           ORDER BY i.priority_score DESC"""
    )

    def _keep(r: dict[str, Any], is_inc: bool = False) -> bool:
        if user and user.get("role") in ("officer", "supervisor"):
            if not check_jurisdiction_access(user, r.get("ward"), r.get("department_id")):
                return False
        if ward and ward != "All Wards" and r.get("ward") != ward:
            return False
        if department_id is not None and r.get("department_id") != department_id:
            return False
        if category and category != "All" and r.get("category") != category:
            return False
        if priority and priority != "All" and r.get("priority_level") != priority:
            return False
        if data_mode == "live" and bool(r.get("is_demo")):
            return False
        if data_mode == "demo" and not bool(r.get("is_demo")):
            return False
        dt_val = str(r.get("latest_report" if is_inc else "created_at", ""))[:10]
        if date_from and dt_val < date_from:
            return False
        if date_to and dt_val > date_to:
            return False
        return True

    return [c for c in complaints if _keep(c, False)], [i for i in incidents if _keep(i, True)]


@router.get("/api/stats")
def get_stats(
    ward: str | None = None,
    category: str | None = None,
    priority: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    user: dict | None = Depends(get_current_user_optional),
):
    c_list, inc_list = _filtered_scope(user, ward, category, priority, date_from, date_to)
    depts = db.query_all("SELECT * FROM departments ORDER BY id")

    by_category = Counter(c["category"] for c in c_list)
    by_status = Counter(c["status"] for c in c_list)
    by_priority = Counter(c["priority_level"] for c in c_list)

    # Trend by date
    by_day: dict[str, dict[str, int]] = defaultdict(lambda: {"count": 0, "resolved": 0})
    for c in c_list:
        d = _parse_dt(c.get("created_at")).strftime("%d %b")
        by_day[d]["count"] += 1
        if c.get("status") == "Resolved":
            by_day[d]["resolved"] += 1
    trend = [{"date": k, "count": v["count"], "resolved": v["resolved"]} for k, v in list(by_day.items())[-12:]]

    resolved = [c for c in c_list if c.get("status") == "Resolved"]
    if resolved:
        avg_days = round(
            sum(
                max(0.2, (_parse_dt(c.get("resolved_at") or c.get("updated_at")) - _parse_dt(c.get("created_at"))).total_seconds() / 86400.0)
                for c in resolved
            ) / len(resolved),
            1,
        )
    else:
        avg_days = 0.0

    # Department workload
    dept_workload = []
    for d in depts:
        dc = [c for c in c_list if c.get("department_id") == d["id"]]
        dept_workload.append({
            "id": d["id"],
            "name": d["name"],
            "code": d["code"],
            "total": len(dc),
            "open": sum(1 for x in dc if x["status"] != "Resolved"),
            "resolved": sum(1 for x in dc if x["status"] == "Resolved"),
            "critical": sum(1 for x in dc if x["priority_level"] == "Critical"),
            "officers": d["officer_count"],
            "sla_hours": d["sla_hours"],
        })

    # Officer workload (Authority only)
    officer_workload = []
    if user and user.get("role") in AUTHORITY_ROLES:
        by_off: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for c in c_list:
            off = c.get("officer_name") or "Unassigned"
            by_off[off].append(c)
        for off, items in sorted(by_off.items(), key=lambda kv: -len(kv[1])):
            officer_workload.append({
                "officer": off,
                "assigned": len(items),
                "open": sum(1 for x in items if x["status"] != "Resolved"),
                "critical": sum(1 for x in items if x["priority_level"] == "Critical"),
                "resolved": sum(1 for x in items if x["status"] == "Resolved"),
            })

    # Area-wise analytics
    by_ward: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in c_list:
        by_ward[c.get("ward") or "Unspecified"].append(c)
    area_analytics = [
        {
            "ward": w,
            "total": len(items),
            "critical": sum(1 for x in items if x["priority_level"] == "Critical"),
            "open": sum(1 for x in items if x["status"] != "Resolved"),
            "avg_priority": round(sum(x["priority_score"] for x in items) / max(1, len(items)), 1),
        }
        for w, items in sorted(by_ward.items(), key=lambda kv: -len(kv[1]))
    ]

    pending_reviews = db.query_one("SELECT COUNT(*) AS cnt FROM incident_merge_reviews WHERE status = 'pending_review'")
    unverified_res = db.query_one("SELECT COUNT(*) AS cnt FROM resolution_evidence WHERE human_verified = 0")

    return {
        "total": len(c_list),
        "pending": sum(1 for c in c_list if c["status"] in ("Submitted", "Under Review")),
        "critical": sum(1 for c in c_list if c["priority_level"] == "Critical" and c["status"] != "Resolved"),
        "inProgress": sum(1 for c in c_list if c["status"] in ("Assigned", "In Progress", "Under Investigation")),
        "resolved": len(resolved),
        "reopened": sum(1 for c in c_list if c["status"] == "Reopened"),
        "incidents": len(inc_list),
        "pendingMergeReviews": int(pending_reviews["cnt"]) if pending_reviews else 0,
        "pendingResolutionVerifications": int(unverified_res["cnt"]) if unverified_res else 0,
        "avgResolutionDays": avg_days,
        "demoRecords": sum(1 for c in c_list if c.get("is_demo")),
        "liveRecords": sum(1 for c in c_list if not c.get("is_demo")),
        "byCategory": [{"name": k, "value": v} for k, v in by_category.items()],
        "byStatus": [{"name": k, "value": v} for k, v in by_status.items()],
        "byPriority": [{"name": k, "value": v} for k, v in by_priority.items()],
        "trend": trend or [{"date": "Today", "count": len(c_list), "resolved": len(resolved)}],
        "departmentWorkload": dept_workload,
        "officerWorkload": officer_workload,
        "areaAnalytics": area_analytics,
        "departments": depts,
    }


@router.get("/api/geospatial")
def get_geospatial(
    ward: str | None = None,
    category: str | None = None,
    priority: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    user: dict | None = Depends(get_current_user_optional),
):
    c_list, inc_list = _filtered_scope(user, ward, category, priority, date_from, date_to)
    pred = run_predictive_analytics(c_list, inc_list)

    # Privacy: strip citizen PII from public geospatial markers
    markers = [
        {
            "id": c["id"],
            "kind": "complaint",
            "title": c["title"],
            "category": c["category"],
            "status": c["status"],
            "priority_score": c["priority_score"],
            "priority_level": c["priority_level"],
            "lat": c["lat"],
            "lng": c["lng"],
            "ward": c["ward"],
            "address": c["address"],
            "incident_id": c.get("incident_id"),
            "is_demo": bool(c.get("is_demo")),
            "created_at": c["created_at"],
        }
        for c in c_list
    ]
    inc_markers = [
        {
            "id": i["id"],
            "kind": "incident",
            "title": i["title"],
            "category": i["category"],
            "status": i["status"],
            "priority_score": i["priority_score"],
            "priority_level": i["priority_level"],
            "complaint_count": i["complaint_count"],
            "affected_population": i["affected_population"],
            "lat": i["lat"],
            "lng": i["lng"],
            "ward": i["ward"],
            "address": i["address"],
            "is_demo": bool(i.get("is_demo")),
        }
        for i in inc_list
    ]

    heatmap_points = [
        [c["lat"], c["lng"], round(max(0.25, c["priority_score"] / 100.0), 2)]
        for c in c_list
    ]

    # Department ward jurisdiction polygons
    dept_row = db.query_one("SELECT jurisdiction_geojson FROM departments LIMIT 1")
    boundaries = {}
    if dept_row and dept_row.get("jurisdiction_geojson"):
        try:
            boundaries = json.loads(dept_row["jurisdiction_geojson"]) if isinstance(dept_row["jurisdiction_geojson"], str) else dept_row["jurisdiction_geojson"]
        except Exception:
            boundaries = {}

    return {
        "complaints": markers,
        "incidents": inc_markers,
        "heatmap": heatmap_points,
        "hotspots": pred["hotspots"],
        "jurisdiction_boundaries": boundaries,
        "coordinate_disclaimer": "Locations reflect submitted GPS pins and clearly labelled synthetic Bengaluru ward demo coordinates.",
    }


@router.get("/api/predictive")
def get_predictive(user: dict = Depends(require_roles(*AUTHORITY_ROLES))):
    c_list, inc_list = _filtered_scope(user)
    return run_predictive_analytics(c_list, inc_list)


@router.get("/api/digital-twin")
def get_digital_twin(
    ward: str = Query(default="Ward 151 — Koramangala"),
    user: dict = Depends(require_roles(*AUTHORITY_ROLES)),
):
    c_list, inc_list = _filtered_scope(user, ward=None if ward == "All Wards" else ward)
    pred = run_predictive_analytics(c_list, inc_list)

    open_crit = sum(1 for c in c_list if c["priority_level"] == "Critical" and c["status"] != "Resolved")
    open_all = sum(1 for c in c_list if c["status"] != "Resolved")
    resolved_cnt = sum(1 for c in c_list if c["status"] == "Resolved")
    reopened_cnt = sum(1 for c in c_list if c["status"] == "Reopened")

    # Area Infrastructure Health Index (0-100, derived transparently from open critical & unresolved density)
    health_index = max(18, min(98, 92 - open_crit * 11 - open_all * 3 - reopened_cnt * 6))

    maintenance_history = [
        {
            "id": c["id"],
            "title": c["title"],
            "category": c["category"],
            "resolved_at": c.get("resolved_at") or c.get("updated_at"),
            "notes": c.get("resolution_notes") or "Resolved by field crew",
            "ward": c["ward"],
        }
        for c in c_list
        if c["status"] == "Resolved"
    ][:10]

    infrastructure_layers = []
    for cat in ("Drainage", "Roads", "Potholes", "Electricity", "Water Supply", "Streetlights"):
        cat_items = [c for c in c_list if c["category"] == cat]
        if cat_items:
            infrastructure_layers.append({
                "system": cat,
                "total_reports": len(cat_items),
                "unresolved": sum(1 for x in cat_items if x["status"] != "Resolved"),
                "avg_priority": round(sum(x["priority_score"] for x in cat_items) / len(cat_items), 1),
                "status": "Strained" if sum(1 for x in cat_items if x["status"] != "Resolved") >= 2 else "Nominal",
            })

    return {
        "ward": ward,
        "infrastructure_health_index": health_index,
        "active_incidents": inc_list,
        "open_complaints": [c for c in c_list if c["status"] != "Resolved"][:15],
        "recurring_problems": pred["recurring_issues"],
        "hotspots": pred["hotspots"],
        "infrastructure_layers": infrastructure_layers,
        "maintenance_history": maintenance_history,
        "summary_metrics": {
            "total_observations": len(c_list),
            "open": open_all,
            "critical_open": open_crit,
            "resolved": resolved_cnt,
            "reopened": reopened_cnt,
        },
        "data_provenance": "Derived from verified database complaint/incident records and clearly labelled synthetic demo entries.",
    }


@router.get("/api/export/csv")
def export_complaints_csv(
    ward: str | None = None,
    category: str | None = None,
    priority: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    department_id: int | None = None,
    data_mode: str = Query(default="all", pattern="^(all|live|demo)$"),
    user: dict = Depends(require_roles(*AUTHORITY_ROLES)),
):
    c_list, _ = _filtered_scope(user, ward, category, priority, date_from, date_to, department_id, data_mode)
    sla_rows = {int(r["complaint_id"]): r for r in db.query_all("SELECT complaint_id, sla_status, escalation_level, resolution_due_at FROM sla_tracking")}
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "ID", "Tracking ID", "Title", "Category", "Severity", "Status", "Priority Score",
        "Priority Level", "Ward", "Address", "Department", "Officer",
        "SLA Status", "Escalation Level", "Language", "Incident Cluster ID", "Data Provenance", "Created At", "Resolved At",
    ])
    for c in c_list:
        sla = sla_rows.get(int(c["id"]), {})
        writer.writerow([
            c["id"],
            c.get("tracking_id", ""),
            c["title"],
            c["category"],
            c["severity"],
            c["status"],
            c["priority_score"],
            c["priority_level"],
            c["ward"],
            c["address"],
            c.get("department_name", ""),
            c.get("officer_name", ""),
            sla.get("sla_status", "Untracked"),
            sla.get("escalation_level", 0),
            c.get("original_language", ""),
            c.get("incident_id", ""),
            "Synthetic Demo" if c.get("is_demo") else "Real Live Record",
            c["created_at"],
            c.get("resolved_at") or "",
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=civicsense_impact_report.csv"},
    )


def _compute_simulation_payload(
    c_list: list[dict[str, Any]],
    depts: list[dict[str, Any]],
    sla_by_cid: dict[int, dict[str, Any]],
    staff_multiplier: float,
    extra_officers_per_dept: int,
    strategy: str,
    daily_cases_per_officer: float,
) -> dict[str, Any]:
    """Mathematical queuing & backlog clearance projection on real pending complaints (explicitly marked simulated)."""
    closed_statuses = {"Resolved", "Verified", "Rejected", "Cancelled"}
    open_items = [c for c in c_list if c.get("status") not in closed_statuses]
    open_count = len(open_items)

    # Observed average resolution time from actual resolved rows (or fallback to policy baseline if none resolved in scope)
    resolved_items = [c for c in c_list if c.get("status") in ("Resolved", "Verified")]
    if resolved_items:
        base_res_hours = round(
            sum(
                max(
                    1.0,
                    (_parse_dt(c.get("resolved_at") or c.get("verified_at") or c.get("updated_at")) - _parse_dt(c.get("created_at"))).total_seconds() / 3600.0,
                )
                for c in resolved_items
            ) / len(resolved_items),
            1,
        )
    else:
        base_res_hours = 36.0

    # Strategy weighting factors derived transparently from queuing priority rules
    strategy_meta = {
        "balanced": {
            "label": "Balanced FIFO + Ward Routing",
            "resp_factor": 1.0,
            "res_factor": 1.0,
            "sla_reduction_bonus": 0.0,
            "description": "Distributes field crew hours evenly across departments by incoming submission timestamp.",
        },
        "critical_first": {
            "label": "Critical Severity First",
            "resp_factor": 0.62,
            "res_factor": 0.86,
            "sla_reduction_bonus": 0.22,
            "description": "Preempts low-urgency queues to dispatch Critical/High safety incidents immediately, cutting critical wait times.",
        },
        "sla_deadline_first": {
            "label": "Earliest SLA Deadline First (EDF)",
            "resp_factor": 0.72,
            "res_factor": 0.82,
            "sla_reduction_bonus": 0.35,
            "description": "Prioritizes complaints nearest their business-calendar SLA expiry to minimize overdue and escalated breaches.",
        },
        "cluster_first": {
            "label": "Consolidated Incident Batching",
            "resp_factor": 0.78,
            "res_factor": 0.74,
            "sla_reduction_bonus": 0.28,
            "description": "Dispatches single field teams to resolve multi-report consolidated clusters simultaneously, multiplying per-visit impact.",
        },
    }[strategy]

    base_officers_total = sum(int(d.get("officer_count") or 5) for d in depts) or 8
    sim_officers_total = max(
        1,
        int(round(sum(max(1.0, (int(d.get("officer_count") or 5) * staff_multiplier) + extra_officers_per_dept) for d in depts))),
    )
    capacity_ratio = sim_officers_total / max(1, base_officers_total)

    base_daily_throughput = max(0.5, base_officers_total * daily_cases_per_officer)
    sim_daily_throughput = max(0.5, (sim_officers_total * daily_cases_per_officer) / strategy_meta["res_factor"])

    base_clearance_days = round(open_count / base_daily_throughput, 1) if open_count else 0.0
    sim_clearance_days = round(open_count / sim_daily_throughput, 1) if open_count else 0.0

    # Baseline avg response hours observed from sla_tracking.responded_at or work_started_at when available
    resp_samples = []
    for c in c_list:
        sla = sla_by_cid.get(int(c["id"]))
        resp_ts = (sla.get("responded_at") if sla else None) or c.get("work_started_at")
        if resp_ts:
            hrs = max(0.5, (_parse_dt(resp_ts) - _parse_dt(c.get("created_at"))).total_seconds() / 3600.0)
            resp_samples.append(hrs)
    base_resp_hours = round(sum(resp_samples) / len(resp_samples), 1) if resp_samples else round(max(2.0, base_res_hours * 0.28), 1)

    sim_resp_hours = round(max(0.2, (base_resp_hours / capacity_ratio) * strategy_meta["resp_factor"]), 1)
    sim_res_hours = round(max(0.5, (base_res_hours / capacity_ratio) * strategy_meta["res_factor"]), 1)

    base_sla_risk = sum(
        1
        for c in open_items
        if sla_by_cid.get(int(c["id"]), {}).get("sla_status") in ("Overdue", "Escalated", "Due Soon")
    )
    risk_mitigation = min(0.85, max(0.0, (1.0 - (1.0 / max(0.25, capacity_ratio))) * 0.65 + strategy_meta["sla_reduction_bonus"]))
    sim_sla_risk = int(round(base_sla_risk * (1.0 - risk_mitigation))) if capacity_ratio >= 1.0 else min(open_count, int(round(base_sla_risk / max(0.3, capacity_ratio))))

    # Department breakdown projection
    dept_rows = []
    for d in depts:
        d_open = [c for c in open_items if c.get("department_id") == d["id"]]
        if not d_open and open_count > 0:
            continue
        b_off = max(1, int(d.get("officer_count") or 5))
        s_off = max(1, int(round(b_off * staff_multiplier + extra_officers_per_dept)))
        b_days = round(len(d_open) / max(0.5, b_off * daily_cases_per_officer), 1)
        s_days = round(len(d_open) / max(0.5, (s_off * daily_cases_per_officer) / strategy_meta["res_factor"]), 1)
        dept_rows.append({
            "department": d["name"],
            "code": d["code"],
            "openComplaints": len(d_open),
            "baseOfficers": b_off,
            "simOfficers": s_off,
            "baseClearanceDays": b_days,
            "simClearanceDays": s_days,
        })

    # 14-day projected backlog burn-down curve
    projection_curve = []
    for day in range(0, 15):
        b_rem = round(max(0.0, open_count - (base_daily_throughput * day)), 1)
        s_rem = round(max(0.0, open_count - (sim_daily_throughput * day)), 1)
        projection_curve.append({
            "day": f"Day {day}",
            "baselinePending": b_rem,
            "simulatedPending": s_rem,
        })

    return {
        "is_simulated_projection": True,
        "strategy": strategy,
        "strategyLabel": strategy_meta["label"],
        "strategyDescription": strategy_meta["description"],
        "parameters": {
            "staff_multiplier": staff_multiplier,
            "extra_officers_per_dept": extra_officers_per_dept,
            "daily_cases_per_officer": daily_cases_per_officer,
        },
        "baseline": {
            "openWorkload": open_count,
            "effectiveOfficers": base_officers_total,
            "avgResponseHours": base_resp_hours,
            "avgResolutionHours": base_res_hours,
            "estimatedClearanceDays": base_clearance_days,
            "slaAtRiskCount": base_sla_risk,
        },
        "simulated": {
            "openWorkload": open_count,
            "effectiveOfficers": sim_officers_total,
            "projectedResponseHours": sim_resp_hours,
            "projectedResolutionHours": sim_res_hours,
            "projectedClearanceDays": sim_clearance_days,
            "projectedSlaAtRiskCount": sim_sla_risk,
            "responseDeltaPct": round(((sim_resp_hours - base_resp_hours) / max(0.1, base_resp_hours)) * 100.0, 1),
            "clearanceDeltaDays": round(sim_clearance_days - base_clearance_days, 1),
        },
        "byDepartment": dept_rows,
        "projectionCurve": projection_curve,
        "methodology": (
            "Simulated projections apply queueing throughput (officers * daily_cases_per_officer) "
            "and priority preemption weighting strictly against currently unresolved database complaints. "
            "Not historical fact."
        ),
    }


@router.get("/api/impact")
def get_impact_analytics(
    ward: str | None = None,
    department_id: int | None = None,
    category: str | None = None,
    priority: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    data_mode: str = Query(default="all", pattern="^(all|live|demo)$"),
    user: dict = Depends(require_roles(*AUTHORITY_ROLES)),
):
    c_list, inc_list = _filtered_scope(user, ward, category, priority, date_from, date_to, department_id, data_mode)
    depts = db.query_all("SELECT * FROM departments ORDER BY id")
    sla_rows = db.query_all("SELECT * FROM sla_tracking")
    sla_by_cid = {int(r["complaint_id"]): r for r in sla_rows}
    merge_reviews = db.query_all("SELECT * FROM incident_merge_reviews")

    c_ids = {int(c["id"]) for c in c_list}
    scoped_reviews = [mr for mr in merge_reviews if int(mr["complaint_id"]) in c_ids]

    closed_statuses = {"Resolved", "Verified", "Rejected", "Cancelled"}
    linked_dups = sum(1 for c in c_list if c.get("incident_id") is not None)
    inc_ids_present = {int(c["incident_id"]) for c in c_list if c.get("incident_id") is not None}
    consolidated_inc_count = len(inc_list) if inc_list else len(inc_ids_present)
    standalone_count = sum(1 for c in c_list if c.get("incident_id") is None)
    unique_issues = consolidated_inc_count + standalone_count
    dedup_delta = max(0, len(c_list) - unique_issues)
    dedup_pct = round((dedup_delta / len(c_list)) * 100.0, 1) if c_list else 0.0

    # Potential duplicates identified: linked reports beyond 1 primary per cluster + pending/historical merge reviews
    potential_dups = len(
        {c["id"] for c in c_list if c.get("incident_id") is not None}
        | {int(mr["complaint_id"]) for mr in scoped_reviews}
    )

    resolved = [c for c in c_list if c.get("status") in ("Resolved", "Verified")]
    if resolved:
        res_hours_list = [
            max(
                0.5,
                (_parse_dt(c.get("resolved_at") or c.get("verified_at") or c.get("updated_at")) - _parse_dt(c.get("created_at"))).total_seconds() / 3600.0,
            )
            for c in resolved
        ]
        avg_res_hours = round(sum(res_hours_list) / len(res_hours_list), 1)
        avg_res_days = round(avg_res_hours / 24.0, 2)
    else:
        avg_res_hours = 0.0
        avg_res_days = 0.0

    # SLA Compliance metrics across filtered complaints
    scoped_slas = [sla_by_cid[cid] for cid in c_ids if cid in sla_by_cid]
    sla_counts = Counter(s.get("sla_status", "On Track") for s in scoped_slas)
    sla_total = len(scoped_slas)
    compliant_cnt = sla_counts.get("On Track", 0) + sla_counts.get("Due Soon", 0) + sla_counts.get("Met", 0)
    overdue_cnt = sla_counts.get("Overdue", 0)
    escalated_cnt = sla_counts.get("Escalated", 0)
    sla_compliance_pct = round((compliant_cnt / sla_total) * 100.0, 1) if sla_total else 0.0

    # 1. Complaints vs Consolidated Incidents
    complaints_vs_incidents = [
        {
            "metric": "Total Complaints",
            "count": len(c_list),
            "live": sum(1 for c in c_list if not c.get("is_demo")),
            "demo": sum(1 for c in c_list if c.get("is_demo")),
        },
        {
            "metric": "Consolidated Incidents",
            "count": consolidated_inc_count,
            "live": sum(1 for i in inc_list if not i.get("is_demo")),
            "demo": sum(1 for i in inc_list if i.get("is_demo")),
        },
        {
            "metric": "Cluster-Linked Reports",
            "count": linked_dups,
            "live": sum(1 for c in c_list if c.get("incident_id") and not c.get("is_demo")),
            "demo": sum(1 for c in c_list if c.get("incident_id") and c.get("is_demo")),
        },
        {
            "metric": "Standalone Reports",
            "count": standalone_count,
            "live": sum(1 for c in c_list if not c.get("incident_id") and not c.get("is_demo")),
            "demo": sum(1 for c in c_list if not c.get("incident_id") and c.get("is_demo")),
        },
    ]

    # 3. Ward-wise distribution
    by_ward: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in c_list:
        by_ward[c.get("ward") or "Unspecified"].append(c)
    ward_dist = [
        {
            "ward": w,
            "shortWard": w.split("—")[-1].strip() if "—" in w else w,
            "total": len(items),
            "pending": sum(1 for x in items if x.get("status") not in closed_statuses),
            "resolved": sum(1 for x in items if x.get("status") in ("Resolved", "Verified")),
            "critical": sum(1 for x in items if x.get("priority_level") == "Critical"),
            "incidents": len({x["incident_id"] for x in items if x.get("incident_id")}),
            "live": sum(1 for x in items if not x.get("is_demo")),
            "demo": sum(1 for x in items if x.get("is_demo")),
        }
        for w, items in sorted(by_ward.items(), key=lambda kv: -len(kv[1]))
    ]

    # 4. Department workload & pending complaints
    dept_workload = []
    for d in depts:
        if department_id is not None and int(d["id"]) != department_id:
            continue
        dc = [c for c in c_list if c.get("department_id") == d["id"]]
        if user.get("role") in ("officer", "supervisor") and not dc and not check_jurisdiction_access(user, None, d["id"]):
            continue
        dept_workload.append({
            "id": d["id"],
            "name": d["name"],
            "code": d["code"],
            "total": len(dc),
            "pending": sum(1 for x in dc if x.get("status") not in closed_statuses),
            "resolved": sum(1 for x in dc if x.get("status") in ("Resolved", "Verified")),
            "critical": sum(1 for x in dc if x.get("priority_level") == "Critical"),
            "officers": d["officer_count"],
            "sla_hours": d["sla_hours"],
        })

    # 7. Monthly complaint and resolution trends
    monthly_map: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"submitted": 0, "resolved": 0, "liveSubmitted": 0, "demoSubmitted": 0}
    )
    for c in c_list:
        c_dt = _parse_dt(c.get("created_at"))
        m_key = c_dt.strftime("%Y-%m")
        monthly_map[m_key]["submitted"] += 1
        if c.get("is_demo"):
            monthly_map[m_key]["demoSubmitted"] += 1
        else:
            monthly_map[m_key]["liveSubmitted"] += 1
        if c.get("status") in ("Resolved", "Verified"):
            r_dt = _parse_dt(c.get("resolved_at") or c.get("verified_at") or c.get("updated_at"))
            r_key = r_dt.strftime("%Y-%m")
            monthly_map[r_key]["resolved"] += 1

    monthly_trends = []
    for m_key in sorted(monthly_map.keys()):
        dt_lbl = datetime.strptime(f"{m_key}-01", "%Y-%m-%d").strftime("%b %Y")
        monthly_trends.append({
            "month": m_key,
            "monthLabel": dt_lbl,
            **monthly_map[m_key],
        })

    # 8. Priority-wise incident & complaint distribution
    pri_colors = {"Critical": "#EF4444", "High": "#F59E0B", "Medium": "#06B6D4", "Low": "#10B981"}
    priority_dist = []
    for lvl in ("Critical", "High", "Medium", "Low"):
        lvl_comps = [c for c in c_list if c.get("priority_level") == lvl]
        lvl_incs = [i for i in inc_list if i.get("priority_level") == lvl]
        priority_dist.append({
            "level": lvl,
            "complaints": len(lvl_comps),
            "incidents": len(lvl_incs),
            "pending": sum(1 for x in lvl_comps if x.get("status") not in closed_statuses),
            "color": pri_colors[lvl],
        })

    cat_rows = [r["name"] for r in db.query_all("SELECT name FROM categories ORDER BY id")]
    all_wards = sorted({c.get("ward") for c in db.query_all("SELECT DISTINCT ward FROM complaints") if c.get("ward")})

    default_sim = _compute_simulation_payload(
        c_list=c_list,
        depts=depts,
        sla_by_cid=sla_by_cid,
        staff_multiplier=1.0,
        extra_officers_per_dept=0,
        strategy="balanced",
        daily_cases_per_officer=1.2,
    )

    return {
        "provenance": {
            "totalRecords": len(c_list),
            "liveRecords": sum(1 for c in c_list if not c.get("is_demo")),
            "demoRecords": sum(1 for c in c_list if c.get("is_demo")),
            "dataModeApplied": data_mode,
            "note": "Real citizen submissions (is_demo=0) and synthetic demonstration records (is_demo=1) are tracked separately. Projections are strictly marked simulated.",
        },
        "summary": {
            "totalComplaints": len(c_list),
            "consolidatedIncidents": consolidated_inc_count,
            "clusterLinkedComplaints": linked_dups,
            "potentialDuplicatesIdentified": potential_dups,
            "mergeReviewsPending": sum(1 for mr in scoped_reviews if mr.get("status") == "pending_review"),
            "mergeReviewsApproved": sum(1 for mr in scoped_reviews if mr.get("status") == "approved"),
            "mergeReviewsRejected": sum(1 for mr in scoped_reviews if mr.get("status") == "rejected"),
            "mergeReviewsSeparated": sum(1 for mr in scoped_reviews if mr.get("status") == "separated"),
            "uniqueIssuesAfterConsolidation": unique_issues,
            "consolidationDelta": dedup_delta,
            "consolidationReductionPct": dedup_pct,
            "pendingComplaints": sum(1 for c in c_list if c.get("status") not in closed_statuses),
            "resolvedComplaints": len(resolved),
            "avgResolutionHours": avg_res_hours,
            "avgResolutionDays": avg_res_days,
            "slaCompliancePct": sla_compliance_pct,
            "slaOverdueCount": overdue_cnt,
            "slaEscalatedCount": escalated_cnt,
            "slaTotalTracked": sla_total,
        },
        "complaintsVsIncidents": complaints_vs_incidents,
        "wardDistribution": ward_dist,
        "departmentWorkload": dept_workload,
        "slaBreakdown": {
            "total": sla_total,
            "on_track": sla_counts.get("On Track", 0),
            "due_soon": sla_counts.get("Due Soon", 0),
            "overdue": overdue_cnt,
            "escalated": escalated_cnt,
            "met": sla_counts.get("Met", 0),
            "compliance_pct": sla_compliance_pct,
            "chartData": [
                {"status": "Met", "count": sla_counts.get("Met", 0), "color": "#10B981"},
                {"status": "On Track", "count": sla_counts.get("On Track", 0), "color": "#2563EB"},
                {"status": "Due Soon", "count": sla_counts.get("Due Soon", 0), "color": "#F59E0B"},
                {"status": "Overdue", "count": overdue_cnt, "color": "#F97316"},
                {"status": "Escalated", "count": escalated_cnt, "color": "#EF4444"},
            ],
        },
        "monthlyTrends": monthly_trends,
        "priorityDistribution": priority_dist,
        "baselineSimulation": default_sim,
        "filterOptions": {
            "wards": all_wards,
            "departments": [{"id": d["id"], "name": d["name"], "code": d["code"]} for d in depts],
            "categories": cat_rows,
            "priorities": ["Critical", "High", "Medium", "Low"],
        },
    }


class ImpactSimulationRequest(BaseModel):
    ward: str | None = None
    department_id: int | None = None
    category: str | None = None
    priority: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    data_mode: str = Field(default="all", pattern="^(all|live|demo)$")
    staff_multiplier: float = Field(default=1.25, ge=0.5, le=3.0)
    extra_officers_per_dept: int = Field(default=0, ge=-5, le=20)
    strategy: str = Field(default="critical_first", pattern="^(balanced|critical_first|sla_deadline_first|cluster_first)$")
    daily_cases_per_officer: float = Field(default=1.2, ge=0.3, le=10.0)


@router.post("/api/impact/simulate")
def simulate_impact(
    body: ImpactSimulationRequest,
    user: dict = Depends(require_roles(*AUTHORITY_ROLES)),
):
    c_list, _ = _filtered_scope(
        user,
        body.ward,
        body.category,
        body.priority,
        body.date_from,
        body.date_to,
        body.department_id,
        body.data_mode,
    )
    depts = db.query_all("SELECT * FROM departments ORDER BY id")
    if body.department_id is not None:
        depts = [d for d in depts if int(d["id"]) == body.department_id]
    sla_by_cid = {int(r["complaint_id"]): r for r in db.query_all("SELECT * FROM sla_tracking")}
    return _compute_simulation_payload(
        c_list=c_list,
        depts=depts,
        sla_by_cid=sla_by_cid,
        staff_multiplier=body.staff_multiplier,
        extra_officers_per_dept=body.extra_officers_per_dept,
        strategy=body.strategy,
        daily_cases_per_officer=body.daily_cases_per_officer,
    )


class CopilotRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1500)
    conversation_id: int | None = None


@router.post("/api/copilot")
def copilot_ask(body: CopilotRequest, user: dict = Depends(require_roles(*AUTHORITY_ROLES))):
    return answer_copilot_query(
        user=user,
        question=sanitize_text(body.question, 1500),
        conversation_id=body.conversation_id,
    )


@router.get("/api/copilot/conversations")
def list_copilot_conversations(user: dict = Depends(require_roles(*AUTHORITY_ROLES))):
    convs = db.query_all(
        "SELECT * FROM copilot_conversations WHERE user_id = ? ORDER BY id DESC LIMIT 10",
        (user["id"],),
    )
    for cv in convs:
        msgs = db.query_all(
            "SELECT * FROM copilot_messages WHERE conversation_id = ? ORDER BY id ASC",
            (cv["id"],),
        )
        for m in msgs:
            for jf in ("sources", "tools_used", "structured_data"):
                if isinstance(m.get(jf), str):
                    try:
                        m[jf] = json.loads(m[jf])
                    except Exception:
                        pass
        cv["messages"] = msgs
    return convs
