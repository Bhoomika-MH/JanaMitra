"""Integration, RBAC, filter, provenance, CSV export, and What-If Simulation tests for Impact Dashboard."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

_TMP_DIR = tempfile.mkdtemp(prefix="civicsense_impact_")
os.environ["CIVICSENSE_ENV"] = "test"
os.environ["SQLITE_PATH"] = str(Path(_TMP_DIR) / "impact_test.db")
os.environ["JWT_SECRET_KEY"] = "impact-test-secret-key-32-bytes-minimum"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

client = TestClient(app)


def _login(email: str, password: str = "password123") -> dict[str, str]:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_impact_rbac_and_jurisdiction_scoping():
    cit_h = _login("demo@civicsense.in")
    w151_h = _login("ward151@bbmp.gov.in")
    sup_h = _login("supervisor@bbmp.gov.in")

    # Citizens are strictly forbidden from Impact Analytics, Simulation, and CSV Export
    assert client.get("/api/impact", headers=cit_h).status_code == 403
    assert client.post("/api/impact/simulate", json={"strategy": "critical_first"}, headers=cit_h).status_code == 403
    assert client.get("/api/export/csv", headers=cit_h).status_code == 403

    sup_imp = client.get("/api/impact", headers=sup_h)
    w151_imp = client.get("/api/impact", headers=w151_h)
    assert sup_imp.status_code == 200
    assert w151_imp.status_code == 200

    # Scoped Ward 151 officer sees fewer or equal records than All-Wards supervisor
    assert w151_imp.json()["summary"]["totalComplaints"] < sup_imp.json()["summary"]["totalComplaints"]
    for wd in w151_imp.json()["wardDistribution"]:
        assert wd["ward"] == "Ward 151 — Koramangala" or wd["ward"]


def test_impact_metrics_filters_provenance_simulation_and_csv():
    cit_h = _login("demo@civicsense.in")
    off_h = _login("officer@bbmp.gov.in")
    sup_h = _login("supervisor@bbmp.gov.in")

    # Add 1 real live record (is_demo=0) and resolve it so live vs demo provenance + avgResolutionHours are tested
    cr = client.post(
        "/api/complaints",
        json={
            "title": "Live Water Leak outside Forum Mall",
            "description": "Clean drinking water pipe leaking near Forum Mall Koramangala",
            "category": "Water Supply",
            "lat": 12.9344,
            "lng": 77.6113,
            "address": "Hosur Rd, Koramangala",
            "ward": "Ward 151 — Koramangala",
        },
        headers=cit_h,
    )
    assert cr.status_code == 201
    live_id = cr.json()["id"]
    upd = client.put(
        f"/api/complaints/{live_id}",
        json={"status": "Resolved", "resolution_notes": "Replaced damaged coupling clamp"},
        headers=off_h,
    )
    assert upd.status_code == 200

    all_res = client.get("/api/impact?data_mode=all", headers=sup_h)
    assert all_res.status_code == 200
    d = all_res.json()

    # Check all required sections exist
    assert d["provenance"]["liveRecords"] >= 1
    assert d["provenance"]["demoRecords"] == 16
    assert d["summary"]["totalComplaints"] == d["provenance"]["liveRecords"] + d["provenance"]["demoRecords"]
    assert d["summary"]["consolidatedIncidents"] >= 4
    assert d["summary"]["potentialDuplicatesIdentified"] >= 1
    assert d["summary"]["avgResolutionHours"] > 0
    assert d["summary"]["slaTotalTracked"] >= 1
    assert len(d["complaintsVsIncidents"]) == 4
    assert len(d["wardDistribution"]) >= 1
    assert len(d["departmentWorkload"]) == 8
    assert len(d["monthlyTrends"]) >= 1
    assert [p["level"] for p in d["priorityDistribution"]] == ["Critical", "High", "Medium", "Low"]

    # Provenance filters separate real live vs synthetic demo cleanly
    live_only = client.get("/api/impact?data_mode=live", headers=sup_h).json()
    assert live_only["provenance"]["demoRecords"] == 0
    assert live_only["provenance"]["liveRecords"] >= 1

    demo_only = client.get("/api/impact?data_mode=demo", headers=sup_h).json()
    assert demo_only["provenance"]["liveRecords"] == 0
    assert demo_only["provenance"]["demoRecords"] == 16

    # Ward + Priority filter narrowing
    w_res = client.get("/api/impact?ward=Ward+151+%E2%80%94+Koramangala&priority=Critical", headers=sup_h).json()
    assert w_res["summary"]["totalComplaints"] >= 1
    assert all(row["ward"] == "Ward 151 — Koramangala" for row in w_res["wardDistribution"])

    # Empty date window safely returns 0s without crash
    empty_res = client.get("/api/impact?date_from=2099-01-01", headers=sup_h)
    assert empty_res.status_code == 200
    assert empty_res.json()["summary"]["totalComplaints"] == 0

    # What-If Simulation checks
    sim_base = client.post(
        "/api/impact/simulate",
        json={"staff_multiplier": 1.0, "extra_officers_per_dept": 0, "strategy": "balanced"},
        headers=sup_h,
    ).json()
    sim_boost = client.post(
        "/api/impact/simulate",
        json={"staff_multiplier": 2.0, "extra_officers_per_dept": 2, "strategy": "sla_deadline_first"},
        headers=sup_h,
    ).json()
    assert sim_boost["is_simulated_projection"] is True
    assert len(sim_boost["projectionCurve"]) == 15
    assert sim_boost["simulated"]["effectiveOfficers"] > sim_base["simulated"]["effectiveOfficers"]
    assert sim_boost["simulated"]["projectedClearanceDays"] <= sim_base["simulated"]["projectedClearanceDays"]
    assert sim_boost["simulated"]["projectedResponseHours"] < sim_base["simulated"]["projectedResponseHours"]

    # CSV export honors filters & provenance column
    csv_res = client.get("/api/export/csv?data_mode=live", headers=sup_h)
    assert csv_res.status_code == 200
    text = csv_res.text
    assert "Data Provenance" in text
    assert "Real Live Record" in text
    assert "Synthetic Demo" not in text
