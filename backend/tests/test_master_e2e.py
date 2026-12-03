"""Master 14-Step End-to-End Integration Test + Edge Cases for All 5 Modules."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

_TMP_DIR = tempfile.mkdtemp(prefix="civicsense_master_e2e_")
os.environ["CIVICSENSE_ENV"] = "test"
os.environ["SQLITE_PATH"] = str(Path(_TMP_DIR) / "master_e2e.db")
os.environ["JWT_SECRET_KEY"] = "master-e2e-secret-key-32-bytes-minimum"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services.sla_service import compute_business_deadline  # noqa: E402

client = TestClient(app)


def _login(email: str, password: str = "password123") -> tuple[str, dict]:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    d = r.json()
    return d["access_token"], d["user"]


def _png_bytes(color: tuple[int, int, int], crater: bool = False) -> bytes:
    img = Image.new("RGB", (128, 128), color)
    if crater:
        ImageDraw.Draw(img).ellipse([28, 28, 100, 100], fill=(15, 15, 18), outline=(220, 45, 45), width=4)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_14_step_master_end_to_end_scenario():
    # Tokens for 4 citizens, officer, supervisor, admin
    c1_tok, _ = _login("demo@civicsense.in")
    c2_tok, _ = _login("kiran.kn@civicsense.in")
    c3_tok, _ = _login("priya@civicsense.in")
    c4_tok, _ = _login("divya.ta@civicsense.in")
    off_tok, _ = _login("officer@bbmp.gov.in")
    sup_tok, _ = _login("supervisor@bbmp.gov.in")
    adm_tok, _ = _login("admin@civicsense.in")

    h1 = {"Authorization": f"Bearer {c1_tok}"}
    h2 = {"Authorization": f"Bearer {c2_tok}"}
    h3 = {"Authorization": f"Bearer {c3_tok}"}
    h4 = {"Authorization": f"Bearer {c4_tok}"}
    hoff = {"Authorization": f"Bearer {off_tok}"}
    hsup = {"Authorization": f"Bearer {sup_tok}"}
    hadm = {"Authorization": f"Bearer {adm_tok}"}

    # Step 1 & 4: Four citizens submit reports about the same pothole using different inputs/languages
    up_before = client.post(
        "/api/media/upload?kind=image",
        files={"file": ("before_pothole.png", _png_bytes((65, 65, 70), crater=True), "image/png")},
        headers=h1,
    )
    assert up_before.status_code == 200
    before_url = up_before.json()["url"]

    reports = [
        (h1, "Deep pothole outside Koramangala 4th Block school", "Deep crater pothole outside school gate causing skids.", "Potholes", 12.9325, 77.6242, before_url, ""),
        (h2, "ಶಾಲೆಯ ಹತ್ತಿರ ರಸ್ತೆ ಗುಂಡಿ", "Koramangala 4th block school ಹತ್ತಿರ ದೊಡ್ಡ ರಸ್ತೆ ಗುಂಡಿ ಅಪಾಯವಾಗಿದೆ", "Auto-detect", 12.9326, 77.6243, "", "Kannada voice transcript"),
        (h3, "स्कूल के पास सड़क पर बड़ा गड्ढा", "Koramangala 4th block school के पास सड़क पर गहरा गड्ढा है खतरा", "Auto-detect", 12.9324, 77.6241, "", ""),
        # 4th report slightly further (550m away) -> triggers human review or consolidation
        (h4, "பள்ளி அருகில் சாலையில் பெரிய குழி", "Koramangala 4th block road pothole dangerous for bikes", "Potholes", 12.9355, 77.6265, "", ""),
    ]

    created_complaints = []
    tracking_ids = set()
    for hdr, title, desc, cat, lat, lng, img_u, aud in reports:
        res = client.post(
            "/api/complaints",
            json={
                "title": title,
                "description": desc,
                "audio_transcript": aud,
                "category": cat,
                "lat": lat,
                "lng": lng,
                "address": "17th Main, Koramangala 4th Block",
                "ward": "Ward 151 — Koramangala",
                "image_url": img_u,
            },
            headers=hdr,
        )
        assert res.status_code == 201, res.text
        d = res.json()
        created_complaints.append(d)
        assert d["tracking_id"].startswith("CS-2026-")
        tracking_ids.add(d["tracking_id"])

    assert len(tracking_ids) == 4
    primary_c = created_complaints[0]
    cid = primary_c["id"]

    # Step 2 & 3: Check Collective Intelligence pending review queue & approve consolidation if any pending
    pending_mr = client.get("/api/incidents/merge-reviews/pending", headers=hoff).json()
    for mr in pending_mr:
        if mr["complaint_id"] in {c["id"] for c in created_complaints} and mr["status"] == "pending_review":
            dec = client.post(
                f"/api/incidents/merge-reviews/{mr['id']}/decide",
                json={"action": "approve", "note": "Verified same road corridor"},
                headers=hoff,
            )
            assert dec.status_code == 200

    # Step 5 & 6: Assigned to Road Maintenance department & SLA deadline calculated
    assert "Roads" in primary_c["departmentRecommendation"]["recommended_department_name"]
    sla_mon = client.get("/api/sla/monitor", headers=hoff).json()
    sla_entry = next((s for s in sla_mon["items"] if s["complaint_id"] == cid), None)
    assert sla_entry is not None
    assert sla_entry["sla_status"] in ("On Track", "Due Soon")

    # Verify business-calendar SLA deadline skips Sunday/non-working hours
    cal_due = compute_business_deadline(
        datetime(2026, 12, 5, 19, 0, tzinfo=timezone.utc),  # Saturday 19:00
        target_hours=4.0,
        working_days=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
        work_start_hour=8,
        work_end_hour=20,
        holidays=[],
    )
    assert cal_due.weekday() == 0  # Rolled past Sunday into Monday!

    # Step 7: Officer receives task on Field Officer mobile interface
    tasks = client.get("/api/field/tasks?view=pending", headers=hoff).json()
    task_for_cid = next((t for t in tasks if t["id"] == cid), None)
    assert task_for_cid is not None

    # Step 8, 9, 10: Citizen listens on WebSocket while Field Officer inspects & sets IN_PROGRESS
    with client.websocket_connect(f"/api/ws/tracking?token={c1_tok}") as ws:
        assert json.loads(ws.receive_text())["type"] == "connected"

        up_prog = client.post(
            "/api/media/upload?kind=image",
            files={"file": ("field_prog.png", _png_bytes((90, 95, 100)), "image/png")},
            headers=hoff,
        )
        insp = client.post(
            "/api/field/inspections",
            json={
                "complaint_id": cid,
                "client_mutation_id": f"e2e_insp_{cid}",
                "gps_lat": 12.9325,
                "gps_lng": 77.6242,
                "remarks": "Barricaded crater and started hot-mix asphalt fill.",
                "evidence_urls": [up_prog.json()["url"]],
                "work_status": "In Progress",
            },
            headers=hoff,
        )
        assert insp.status_code == 200
        assert insp.json()["new_status"] == "In Progress"

        ws_ev = json.loads(ws.receive_text())
        assert ws_ev["type"] in ("notification_created", "complaint_updated")

    # Step 11 & 12: Officer uploads after-repair photograph -> AI compares before & after (NOT auto-verified!)
    up_after = client.post(
        "/api/media/upload?kind=image",
        files={"file": ("after_pothole.png", _png_bytes((118, 122, 126), crater=False), "image/png")},
        headers=hoff,
    )
    res_ev = client.post(
        f"/api/complaints/{cid}/evidence",
        json={
            "evidence_type": "resolution",
            "photo_url": up_after.json()["url"],
            "description": "Hot-mix resurfacing completed and compacted flush with road.",
            "mark_resolved": True,
        },
        headers=hoff,
    )
    assert res_ev.status_code == 200
    assert res_ev.json()["complaint"]["status"] == "Resolved"

    pv_list = client.get("/api/resolution-verifications/pending", headers=hsup).json()
    pv = next((p for p in pv_list if p["complaint_id"] == cid), None)
    assert pv is not None
    assert pv["human_verified"] == 0
    assert "repaired road surface" in pv["ai_visual_diff_summary"].lower()
    assert len(pv["limitations"]) >= 1

    # Step 13: Supervisor verifies resolution
    ver = client.post(
        f"/api/complaints/{cid}/verify-resolution",
        json={"evidence_id": pv["id"], "verified": True, "action": "approve", "note": "Surface repair inspected and approved."},
        headers=hsup,
    )
    assert ver.status_code == 200
    assert ver.json()["status"] == "Verified"

    # Step 14: Citizen sees Verified status, final notification, and submits feedback
    notifs = client.get("/api/notifications", headers=h1).json()
    assert any(n["complaint_id"] == cid and "Verified" in n["title"] for n in notifs)
    fb = client.post(
        f"/api/complaints/{cid}/feedback",
        json={"rating": 5, "comment": "Smooth repair, quick action!", "verified": True},
        headers=h1,
    )
    assert fb.status_code == 201
    assert fb.json()["complaint"]["status"] == "Verified"

    # ---- EDGE CASES ----
    # A. Overdue SLA 3-level automatic escalation (simulated 72h later; never auto-closes!)
    eval_res = client.post("/api/sla/evaluate", json={"simulated_hours_ahead": 72.0}, headers=hadm)
    assert eval_res.status_code == 200
    assert eval_res.json()["new_escalations"] >= 1
    mon_after = client.get("/api/sla/monitor", headers=hadm).json()
    assert any(e["level"] >= 2 for e in mon_after["escalations"])

    # B. Offline sync: idempotent duplicate prevention + conflict detection
    c_off = created_complaints[1]
    mut_id = f"offline_mut_{c_off['id']}"
    sync_res = client.post(
        "/api/field/sync",
        json={
            "mutations": [
                {
                    "client_mutation_id": mut_id,
                    "complaint_id": c_off["id"],
                    "remarks": "Offline field check recorded without network",
                    "work_status": "In Progress",
                },
                # Duplicate mutation ID in same/replay batch -> ignored safely
                {
                    "client_mutation_id": mut_id,
                    "complaint_id": c_off["id"],
                    "remarks": "Duplicate replay",
                    "work_status": "In Progress",
                },
                # Conflict: attempt to modify an already Verified complaint
                {
                    "client_mutation_id": f"conflict_{cid}",
                    "complaint_id": cid,
                    "base_updated_at": "stale-timestamp",
                    "remarks": "Stale offline edit",
                    "work_status": "In Progress",
                },
            ]
        },
        headers=hoff,
    )
    assert sync_res.status_code == 200
    statuses = [r["status"] for r in sync_res.json()["results"]]
    assert statuses == ["synced", "duplicate_ignored", "conflict"]

    # C. Rejected evidence -> Reopened complaint
    c3_id = created_complaints[2]["id"]
    client.post(
        f"/api/complaints/{c3_id}/evidence",
        json={
            "evidence_type": "resolution",
            "photo_url": up_after.json()["url"],
            "description": "Initial patch applied",
            "mark_resolved": True,
        },
        headers=hoff,
    )
    rej = client.post(
        f"/api/complaints/{c3_id}/verify-resolution",
        json={"verified": False, "action": "reject", "note": "Photo unclear; edges unsealed"},
        headers=hsup,
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "Reopened"

    # D. Unauthorised access checks
    assert client.get("/api/field/tasks", headers=h1).status_code == 403
    assert client.get("/api/sla/monitor", headers=h1).status_code == 403
    assert client.get(f"/api/complaints/{cid}/tracking", headers=h2).status_code == 403

    w151_tok, _ = _login("ward151@bbmp.gov.in")
    w151_tasks = client.get("/api/field/tasks?view=all", headers={"Authorization": f"Bearer {w151_tok}"}).json()
    assert all(t["ward"] == "Ward 151 — Koramangala" or t.get("department_code") == "SWD" for t in w151_tasks)
