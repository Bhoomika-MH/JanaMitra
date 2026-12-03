"""Comprehensive acceptance tests for Real-Time Citizen Complaint Tracking System."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

_TMP_DIR = tempfile.mkdtemp(prefix="civicsense_track_test_")
os.environ["CIVICSENSE_ENV"] = "test"
os.environ["SQLITE_PATH"] = str(Path(_TMP_DIR) / "test_tracking.db")
os.environ["JWT_SECRET_KEY"] = "test-tracking-secret-key-32-bytes-minimum"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services.tracking_service import create_notification_once  # noqa: E402

client = TestClient(app)


def _login(email: str, password: str = "password123") -> tuple[str, dict]:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    d = r.json()
    return d["access_token"], d["user"]


def _png_bytes(color: tuple[int, int, int], circle: bool = False) -> bytes:
    img = Image.new("RGB", (96, 96), color)
    if circle:
        ImageDraw.Draw(img).ellipse([20, 20, 76, 76], fill=(20, 20, 20))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_full_realtime_tracking_lifecycle_and_websocket():
    cit_tok, _ = _login("demo@civicsense.in")
    cit_h = {"Authorization": f"Bearer {cit_tok}"}
    off_tok, _ = _login("officer@bbmp.gov.in")
    off_h = {"Authorization": f"Bearer {off_tok}"}

    # 1. Citizen submits complaint -> unique tracking ID
    up1 = client.post(
        "/api/media/upload?kind=image",
        files={"file": ("before.png", _png_bytes((60, 60, 65), circle=True), "image/png")},
        headers=cit_h,
    )
    assert up1.status_code == 200
    before_url = up1.json()["url"]

    create_res = client.post(
        "/api/complaints",
        json={
            "title": "Broken storm drain cover on 5th Cross Koramangala",
            "description": "Concrete slab collapsed near pedestrian crossing creating hazard.",
            "category": "Drainage",
            "severity": "High",
            "lat": 12.9311,
            "lng": 77.6211,
            "address": "5th Cross, Koramangala 3rd Block",
            "ward": "Ward 151 — Koramangala",
            "image_url": before_url,
        },
        headers=cit_h,
    )
    assert create_res.status_code == 201
    comp = create_res.json()
    cid = comp["id"]
    tid = comp["tracking_id"]
    assert tid.startswith("CS-2026-")

    # 2. Citizen sees it in My Complaint Tracking with search by tracking ID
    my_list = client.get(f"/api/complaints/my?q={tid}", headers=cit_h)
    assert my_list.status_code == 200
    assert len(my_list.json()) == 1
    assert my_list.json()[0]["tracking_id"] == tid

    # Connect citizen WebSocket and verify real-time push when officer updates
    with client.websocket_connect(f"/api/ws/tracking?token={cit_tok}") as ws:
        hello = json.loads(ws.receive_text())
        assert hello["type"] == "connected"

        # 3. Officer assigns & sets expected resolution + private internal_notes
        r_assign = client.put(
            f"/api/complaints/{cid}",
            json={
                "status": "Officer Assigned",
                "officer_name": "Anitha Rao",
                "expected_resolution_at": "2026-12-10T18:00:00Z",
                "inspection_details": "Site inspected; replacement precast slab ordered.",
                "internal_notes": "SECRET_ADMIN_MEMO: contractor penalty warning",
            },
            headers=off_h,
        )
        assert r_assign.status_code == 200

        # Citizen WS receives real-time notification / update events
        ev1 = json.loads(ws.receive_text())
        ev2 = json.loads(ws.receive_text())
        assert {ev1["type"], ev2["type"]} & {"complaint_updated", "notification_created"}

        # 4. Officer transitions to IN_PROGRESS + uploads progress photo
        up_prog = client.post(
            "/api/media/upload?kind=image",
            files={"file": ("progress.png", _png_bytes((90, 90, 95)), "image/png")},
            headers=off_h,
        )
        prog_url = up_prog.json()["url"]
        r_prog = client.put(
            f"/api/complaints/{cid}",
            json={
                "status": "IN_PROGRESS",
                "resolution_notes": "Excavation and kerb leveling started.",
                "progress_photo_url": prog_url,
            },
            headers=off_h,
        )
        assert r_prog.status_code == 200
        assert r_prog.json()["status"] == "In Progress"

    # 5. Officer cannot mark Resolved without resolution description
    r_bad_res = client.put(
        f"/api/complaints/{cid}",
        json={"status": "Resolved", "resolution_notes": "   "},
        headers=off_h,
    )
    assert r_bad_res.status_code == 400

    # Officer uploads after evidence and marks Resolved (NOT auto-Verified!)
    up_after = client.post(
        "/api/media/upload?kind=image",
        files={"file": ("after.png", _png_bytes((120, 125, 130)), "image/png")},
        headers=off_h,
    )
    r_ev = client.post(
        f"/api/complaints/{cid}/evidence",
        json={
            "evidence_type": "resolution",
            "photo_url": up_after.json()["url"],
            "description": "Precast drain slab installed and grouted.",
            "mark_resolved": True,
        },
        headers=off_h,
    )
    assert r_ev.status_code == 200
    track_data = r_ev.json()
    assert track_data["complaint"]["status"] == "Resolved"
    assert track_data["timeline"]["current_status"] == "Resolved"
    # Stage 8 (Verified) must still be pending!
    assert track_data["timeline"]["stages"][7]["state"] == "pending"

    # 6. Verify private internal notes and officer personal name are NOT leaked in citizen tracking
    track_citizen = client.get(f"/api/complaints/{cid}/tracking", headers=cit_h).json()
    serialized = json.dumps(track_citizen)
    assert "SECRET_ADMIN_MEMO" not in serialized
    assert "Anitha Rao" not in serialized
    assert track_citizen["complaint"]["expected_resolution_at"] == "2026-12-10T18:00:00Z"

    # 7. Citizen reopens complaint with reason + supporting photo -> prior history preserved
    r_reopen = client.post(
        f"/api/complaints/{cid}/reopen",
        json={"reason": "Slab corner is still rocking when vehicles pass", "evidence_url": before_url},
        headers=cit_h,
    )
    assert r_reopen.status_code == 200
    reopened = r_reopen.json()
    assert reopened["complaint"]["status"] == "Reopened"
    assert reopened["complaint"]["reopen_count"] == 1
    assert len(reopened["public_history"]) >= 5

    # Officer resolves again and citizen confirms -> Verified!
    assert (
        client.put(
            f"/api/complaints/{cid}",
            json={"status": "Resolved", "resolution_notes": "Re-grouted and anchored slab firmly."},
            headers=off_h,
        ).status_code
        == 200
    )
    r_verify = client.post(
        f"/api/complaints/{cid}/feedback",
        json={"rating": 5, "comment": "Fixed properly now, thank you!", "verified": True},
        headers=cit_h,
    )
    assert r_verify.status_code == 201
    verified = r_verify.json()
    assert verified["complaint"]["status"] == "Verified"
    assert verified["timeline"]["stages"][7]["state"] == "completed"


def test_tracking_security_transitions_dedup_and_incident_propagation():
    cit1_tok, cit1 = _login("demo@civicsense.in")
    cit2_tok, _ = _login("priya@civicsense.in")
    off_tok, _ = _login("officer@bbmp.gov.in")
    h1 = {"Authorization": f"Bearer {cit1_tok}"}
    h2 = {"Authorization": f"Bearer {cit2_tok}"}
    hoff = {"Authorization": f"Bearer {off_tok}"}

    # Citizen 2 cannot access Citizen 1's complaint tracking, timeline, history, or reopen
    c1_list = client.get("/api/complaints/my", headers=h1).json()
    assert len(c1_list) >= 1
    c1_id = c1_list[0]["id"]
    assert client.get(f"/api/complaints/{c1_id}/tracking", headers=h2).status_code == 403
    assert client.get(f"/api/complaints/{c1_id}/timeline", headers=h2).status_code == 403
    assert client.get(f"/api/complaints/{c1_id}/history", headers=h2).status_code == 403
    assert client.post(f"/api/complaints/{c1_id}/reopen", json={"reason": "Unauthorized attempt"}, headers=h2).status_code == 403

    # Invalid status transitions blocked
    c_new = client.post(
        "/api/complaints",
        json={
            "title": "Flickering streetlight pole 14",
            "description": "Pole 14 flickering continuously near park entrance.",
            "category": "Streetlights",
            "lat": 12.934,
            "lng": 77.624,
            "ward": "Ward 151 — Koramangala",
        },
        headers=h1,
    ).json()
    new_id = c_new["id"]

    # Cannot jump directly to Verified
    assert client.put(f"/api/complaints/{new_id}", json={"status": "Verified"}, headers=hoff).status_code == 400
    # Cancel complaint, then verify Cancelled -> Resolved is rejected
    assert client.put(f"/api/complaints/{new_id}", json={"status": "Cancelled"}, headers=hoff).status_code == 200
    assert (
        client.put(
            f"/api/complaints/{new_id}",
            json={"status": "Resolved", "resolution_notes": "Should fail"},
            headers=hoff,
        ).status_code
        == 400
    )

    # Duplicate notification prevention with same event_key
    n1 = create_notification_once(
        user_id=cit1["id"],
        user_email=cit1["email"],
        title="Dedup Test",
        message="First",
        notif_type="status",
        complaint_id=c1_id,
        event_key="dedup_unit_key",
    )
    n2 = create_notification_once(
        user_id=cit1["id"],
        user_email=cit1["email"],
        title="Dedup Test",
        message="Duplicate",
        notif_type="status",
        complaint_id=c1_id,
        event_key="dedup_unit_key",
    )
    assert n1 is not None
    assert n2 is None

    # Consolidated incident update propagates public history to linked complaint without leaking other citizens
    linked_c = next((c for c in c1_list if c.get("incident_id")), None)
    assert linked_c is not None
    inc_id = linked_c["incident_id"]
    r_inc = client.put(
        f"/api/incidents/{inc_id}",
        json={"status": "Resolved", "note": "Cluster drainage line desilted and cleared."},
        headers=hoff,
    )
    assert r_inc.status_code == 200
    t_linked = client.get(f"/api/complaints/{linked_c['id']}/tracking", headers=h1).json()
    assert t_linked["incident_summary"]["status"] == "Resolved"
    assert any(h["source"] == "incident_cluster" for h in t_linked["public_history"])
    assert "priya@civicsense.in" not in json.dumps(t_linked)
