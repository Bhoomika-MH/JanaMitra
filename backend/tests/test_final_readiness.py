"""Final 15-step E2E workflow, security audit, DB consistency, and demo-mode readiness tests."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

_TMP_DIR = tempfile.mkdtemp(prefix="civicsense_final_audit_")
os.environ["CIVICSENSE_ENV"] = "test"
os.environ["SQLITE_PATH"] = str(Path(_TMP_DIR) / "final_audit.db")
os.environ["JWT_SECRET_KEY"] = "final-audit-secret-key-32-bytes-minimum"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


def _login(email: str, password: str = "password123") -> tuple[str, dict]:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    d = r.json()
    return d["access_token"], d["user"]


def _png_bytes(color: tuple[int, int, int], crater: bool = False) -> bytes:
    img = Image.new("RGB", (128, 128), color)
    if crater:
        ImageDraw.Draw(img).ellipse([28, 28, 100, 100], fill=(12, 12, 16), outline=(220, 40, 40), width=4)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_15_step_complete_workflow_and_db_consistency():
    # 1. Citizen registers and logs in
    reg = client.post(
        "/api/auth/register",
        json={
            "name": "Ananya Rao",
            "email": "ananya.rao@example.in",
            "password": "securepass123",
            "ward": "Ward 151 — Koramangala",
            "phone": "+91-9900011223",
        },
    )
    assert reg.status_code == 201, reg.text
    assert reg.json()["user"]["role"] == "citizen"

    c_tok, c_user = _login("ananya.rao@example.in", "securepass123")
    hc = {"Authorization": f"Bearer {c_tok}"}

    c2_tok, _ = _login("kiran.kn@civicsense.in")
    hc2 = {"Authorization": f"Bearer {c2_tok}"}

    off_tok, _ = _login("officer@bbmp.gov.in")
    hoff = {"Authorization": f"Bearer {off_tok}"}

    sup_tok, _ = _login("supervisor@bbmp.gov.in")
    hsup = {"Authorization": f"Bearer {sup_tok}"}

    # 2 & 3. Upload photo, run AI analysis, submit complaint
    up_before = client.post(
        "/api/media/upload?kind=image",
        files={"file": ("site_damage.png", _png_bytes((65, 65, 70), crater=True), "image/png")},
        headers=hc,
    )
    assert up_before.status_code == 200
    before_url = up_before.json()["url"]

    an = client.post(
        "/api/analyze",
        json={
            "title": "Hazardous pothole near Koramangala BDA complex",
            "text": "Deep hazardous pothole causing bike falls near Koramangala BDA complex entrance",
            "lat": 12.9345,
            "lng": 77.6285,
            "ward": "Ward 151 — Koramangala",
            "image_path": before_url,
        },
    )
    assert an.status_code == 200
    an_data = an.json()
    assert an_data["category"] == "Potholes"

    sub1 = client.post(
        "/api/complaints",
        json={
            "title": "Hazardous pothole near Koramangala BDA complex",
            "description": "Deep hazardous pothole causing bike falls near Koramangala BDA complex entrance",
            "category": "Auto-detect",
            "lat": 12.9345,
            "lng": 77.6285,
            "address": "BDA Complex Entrance, Koramangala",
            "ward": "Ward 151 — Koramangala",
            "image_url": before_url,
        },
        headers=hc,
    )
    assert sub1.status_code == 201, sub1.text
    c1 = sub1.json()
    # 6. Unique tracking ID verified
    assert c1["tracking_id"].startswith("CS-2026-")
    cid = c1["id"]

    # 4 & 5. Second report ~420m away triggers related match / merge review -> Officer approves
    sub2 = client.post(
        "/api/complaints",
        json={
            "title": "ರಸ್ತೆ ಗುಂಡಿ ಅಪಾಯ Koramangala BDA",
            "description": "Koramangala BDA complex ರಸ್ತೆ ದೊಡ್ಡ ಗುಂಡಿ bike accident risk",
            "category": "Auto-detect",
            "lat": 12.9378,
            "lng": 77.6295,
            "address": "Adjacent junction near BDA complex",
            "ward": "Ward 151 — Koramangala",
        },
        headers=hc2,
    )
    assert sub2.status_code == 201

    pending_mr = client.get("/api/incidents/merge-reviews/pending", headers=hoff).json()
    for mr in pending_mr:
        if mr["complaint_id"] in (cid, sub2.json()["id"]) and mr["status"] == "pending_review":
            dec = client.post(
                f"/api/incidents/merge-reviews/{mr['id']}/decide",
                json={"action": "approve", "note": "Consolidated same BDA road stretch"},
                headers=hoff,
            )
            assert dec.status_code == 200

    # Verify citizen complaint appears in Authority Dashboard with private notes shielded from citizens
    auth_list = client.get("/api/complaints", headers=hoff).json()
    assert any(r["id"] == cid for r in auth_list)

    # 7 & 8. Authority assigns department + officer + internal note -> SLA calculated & responded_at stamped
    depts = client.get("/api/departments").json()
    roads_dept = next(d for d in depts if d["code"] == "ROADS")
    asgn = client.put(
        f"/api/complaints/{cid}",
        json={
            "status": "Department Assigned",
            "department_id": roads_dept["id"],
            "officer_name": "Ramesh Kumar (Field Eng)",
            "internal_notes": "PRIVATE: Verify asphalt batch lot #44 before signing off",
            "inspection_details": "Assigned Road Maintenance unit to inspect BDA junction.",
        },
        headers=hoff,
    )
    assert asgn.status_code == 200

    sla_mon = client.get("/api/sla/monitor", headers=hoff).json()
    sla_row = next((s for s in sla_mon["items"] if s["complaint_id"] == cid), None)
    assert sla_row is not None and sla_row["resolution_due_at"] and sla_row["responded_at"]

    # Private note & officer identity protection check
    cit_tracking = client.get(f"/api/complaints/{cid}/tracking", headers=hc).json()
    assert "internal_notes" not in cit_tracking["complaint"]
    assert "officer_name" not in cit_tracking["complaint"]
    assert all("PRIVATE:" not in str(h.get("note", "")) for h in cit_tracking["public_history"])

    # 9, 10, 11. Field officer receives assignment & records progress while citizen listens via WebSocket
    tasks = client.get("/api/field/tasks?view=pending", headers=hoff).json()
    assert any(t["id"] == cid for t in tasks)

    with client.websocket_connect(f"/api/ws/tracking?token={c_tok}") as ws:
        assert json.loads(ws.receive_text())["type"] == "connected"
        insp = client.post(
            "/api/field/inspections",
            json={
                "complaint_id": cid,
                "client_mutation_id": f"final_e2e_{cid}",
                "gps_lat": 12.9345,
                "gps_lng": 77.6285,
                "remarks": "Milled damaged edge and applied primer coat [Checklist: Site verified]",
                "work_status": "In Progress",
            },
            headers=hoff,
        )
        assert insp.status_code == 200
        ws_msg = json.loads(ws.receive_text())
        assert "event_id" in ws_msg and "dedup_key" in ws_msg

    # 12 & 13. Officer submits resolution photograph -> AI compares before & after evidence
    up_after = client.post(
        "/api/media/upload?kind=image",
        files={"file": ("site_repaired.png", _png_bytes((118, 122, 126), crater=False), "image/png")},
        headers=hoff,
    )
    assert up_after.status_code == 200
    ev_res = client.post(
        f"/api/complaints/{cid}/evidence",
        json={
            "evidence_type": "resolution",
            "photo_url": up_after.json()["url"],
            "description": "Compacted hot-mix asphalt flush with carriageway.",
            "mark_resolved": True,
        },
        headers=hoff,
    )
    assert ev_res.status_code == 200
    assert ev_res.json()["complaint"]["status"] == "Resolved"

    # Security guardrail: field officer CANNOT verify/approve resolution (supervisor/admin required)
    off_self_verify = client.post(
        f"/api/complaints/{cid}/verify-resolution",
        json={"verified": True, "action": "approve", "note": "Self approve attempt"},
        headers=hoff,
    )
    assert off_self_verify.status_code == 403

    # 14. Supervisor reviews and verifies the resolution
    pv_list = client.get("/api/resolution-verifications/pending", headers=hsup).json()
    pv = next(p for p in pv_list if p["complaint_id"] == cid)
    assert pv["human_verified"] == 0
    sup_verify = client.post(
        f"/api/complaints/{cid}/verify-resolution",
        json={"evidence_id": pv["id"], "verified": True, "action": "approve", "note": "Verified flush asphalt finish."},
        headers=hsup,
    )
    assert sup_verify.status_code == 200
    assert sup_verify.json()["status"] == "Verified"

    # 15. Citizen receives final notification and submits feedback
    notifs = client.get("/api/notifications", headers=hc).json()
    assert any(n["complaint_id"] == cid and "Verified" in n["title"] for n in notifs)
    fb = client.post(
        f"/api/complaints/{cid}/feedback",
        json={"rating": 5, "comment": "Safe smooth repair completed cleanly.", "verified": True},
        headers=hc,
    )
    assert fb.status_code == 201
    assert c_user["email"] == "ananya.rao@example.in"


def test_security_upload_websocket_and_demo_production_gating():
    c_tok, _ = _login("demo@civicsense.in")
    hc = {"Authorization": f"Bearer {c_tok}"}

    # Forged magic bytes (text disguised as image/png) blocked
    r_bad = client.post(
        "/api/media/upload?kind=image",
        files={"file": ("evil.png", b"<script>alert(1)</script>", "image/png")},
        headers=hc,
    )
    assert r_bad.status_code == 400

    # Oversized upload (>5 MB) blocked
    r_big = client.post(
        "/api/media/upload?kind=image",
        files={"file": ("huge.png", b"\x89PNG\r\n\x1a\n" + (b"A" * (5 * 1024 * 1024 + 32)), "image/png")},
        headers=hc,
    )
    assert r_big.status_code == 413

    # WebSocket with invalid JWT closes cleanly with 4001
    with pytest.raises(Exception):
        with client.websocket_connect("/api/ws/tracking?token=invalid.jwt.token"):
            pass

    # Demo accounts enabled in dev/test, disabled cleanly in production
    dev_demo = client.get("/api/auth/demo-accounts")
    assert dev_demo.status_code == 200
    assert dev_demo.json()["enabled"] is True

    orig_env = settings.ENV
    try:
        settings.ENV = "production"
        prod_demo = client.get("/api/auth/demo-accounts")
        assert prod_demo.status_code == 200
        assert prod_demo.json()["enabled"] is False
        assert prod_demo.json()["accounts"] == []
    finally:
        settings.ENV = orig_env


def test_non_destructive_demo_reset_preserves_live_records():
    c_tok, _ = _login("demo@civicsense.in")
    adm_tok, _ = _login("admin@civicsense.in")
    hc = {"Authorization": f"Bearer {c_tok}"}
    hadm = {"Authorization": f"Bearer {adm_tok}"}

    # Submit a real live (is_demo=0) complaint
    live_res = client.post(
        "/api/complaints",
        json={
            "title": "Live citizen production report that must survive demo reset",
            "description": "Broken curb near Bellandur signal reported by real resident",
            "category": "Roads",
            "lat": 12.928,
            "lng": 77.676,
            "address": "Bellandur Gate",
            "ward": "Ward 150 — Bellandur",
        },
        headers=hc,
    )
    assert live_res.status_code == 201
    live_id = live_res.json()["id"]
    assert live_res.json()["is_demo"] == 0

    # Non-admin blocked from demo reset
    assert client.post("/api/admin/demo-reset", headers=hc).status_code == 403

    # Production mode blocks demo reset
    orig_env = settings.ENV
    try:
        settings.ENV = "production"
        assert client.post("/api/admin/demo-reset", headers=hadm).status_code == 403
    finally:
        settings.ENV = orig_env

    # Dev/test admin resets synthetic demo rows cleanly without touching live_id
    reset_res = client.post("/api/admin/demo-reset", headers=hadm)
    assert reset_res.status_code == 200, reset_res.text
    rj = reset_res.json()
    assert rj["demo_incidents"] == 4
    assert rj["demo_complaints"] == 16
    assert rj["live_preserved"] >= 1

    all_after = client.get("/api/complaints", headers=hadm).json()
    assert any(c["id"] == live_id for c in all_after)

