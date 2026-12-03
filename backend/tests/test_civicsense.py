"""Comprehensive unit, security, integration, and 10-step hackathon E2E tests."""
from __future__ import annotations

import os
import sys
import tempfile
import time
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

# Configure isolated test DB before importing app
_TMP_DIR = tempfile.mkdtemp(prefix="civicsense_test_")
os.environ["CIVICSENSE_ENV"] = "test"
os.environ["SQLITE_PATH"] = str(Path(_TMP_DIR) / "test_civicsense.db")
os.environ["JWT_SECRET_KEY"] = "test-secret-key-for-civicsense-pytest-suite-32bytes"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services.ai_engine import (  # noqa: E402
    classify_complaint,
    compute_match_breakdown,
    compute_priority,
    cosine_similarity,
    detect_language,
    embed_text,
    translate_preserving_original,
)
from app.services.vision_verify import compare_before_after  # noqa: E402

client = TestClient(app)


def _login(email: str, password: str = "password123") -> tuple[str, dict]:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    data = res.json()
    return data["access_token"], data["user"]


def _make_png_bytes(color: tuple[int, int, int], draw_crater: bool = False) -> bytes:
    img = Image.new("RGB", (128, 128), color)
    if draw_crater:
        d = ImageDraw.Draw(img)
        d.ellipse([30, 30, 98, 98], fill=(20, 20, 20), outline=(220, 40, 40), width=4)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_multilingual_detection_and_translation():
    samples = [
        ("Deep pothole on 80ft Road near school", "en"),
        ("ಶಾಲೆಯ ಹತ್ತಿರ ರಸ್ತೆ ಗುಂಡಿ ಅಪಾಯವಾಗಿದೆ", "kn"),
        ("स्कूल के पास सड़क पर बड़ा गड्ढा है खतरा", "hi"),
        ("பள்ளி அருகில் சாலையில் பெரிய குழி ஆபத்து", "ta"),
        ("పాఠశాల దగ్గర రోడ్డుపై పెద్ద గుంట ప్రమాదం", "te"),
    ]
    for text, expected_code in samples:
        lang = detect_language(text)
        assert lang["code"] == expected_code
        trans = translate_preserving_original(text, lang)
        assert trans["original_text"] == text
        cls = classify_complaint(text, trans["translated_text"])
        assert cls["category"] in ("Potholes", "Roads", "Public Safety")


def test_semantic_matching_and_anti_false_merge_guardrails():
    cfg = {
        "weight_semantic": 0.40,
        "weight_geo": 0.25,
        "weight_category": 0.15,
        "weight_time": 0.10,
        "weight_context": 0.10,
    }
    en_report = {
        "title": "Large pothole near Koramangala school",
        "description": "Deep road pothole causing two-wheeler accidents near school gate",
        "category": "Potholes",
        "lat": 12.9352,
        "lng": 77.6245,
        "ward": "Ward 151 — Koramangala",
    }
    kn_report_same_spot = {
        "title": "ಶಾಲೆಯ ಹತ್ತಿರ ರಸ್ತೆ ಗುಂಡಿ",
        "description": "Koramangala school near road pothole accident danger",
        "translated_text": "Koramangala school near road pothole accident danger",
        "category": "Potholes",
        "lat": 12.9354,
        "lng": 77.6247,
        "ward": "Ward 151 — Koramangala",
    }
    far_same_wording = {
        "title": "Large pothole near school",
        "description": "Deep road pothole causing two-wheeler accidents near school gate",
        "category": "Potholes",
        "lat": 13.0358,  # Hebbal (~11.5 km away!)
        "lng": 77.5970,
        "ward": "Ward 21 — Hebbal",
    }
    near_different_issue = {
        "title": "Park bench repainting needed",
        "description": "Slight paint peeling on garden bench inside park",
        "category": "Parks",
        "lat": 12.93525,
        "lng": 77.62455,
        "ward": "Ward 151 — Koramangala",
    }

    m_same = compute_match_breakdown(kn_report_same_spot, en_report, cfg)
    m_far = compute_match_breakdown(far_same_wording, en_report, cfg)
    m_diff = compute_match_breakdown(near_different_issue, en_report, cfg)

    assert m_same["M"] >= 0.68, f"Expected cross-lingual same-location match >=0.68, got {m_same}"
    assert m_far["M"] < 0.48, f"Guardrail failed: far wording-only match was {m_far}"
    assert m_diff["M"] < 0.48, f"Guardrail failed: near unrelated issue was {m_diff}"


def test_priority_guardrail_and_vision_verification():
    # Low severity with 50 reports must NOT inflate to Critical
    pr = compute_priority(severity="Low", category="Parks", report_count=50, days_open=1)
    assert pr["level"] != "Critical"
    assert pr["score"] <= 60

    before = _make_png_bytes((70, 70, 75), draw_crater=True)
    after_fixed = _make_png_bytes((105, 110, 115), draw_crater=False)
    res_changed = compare_before_after(before, after_fixed)
    assert res_changed["requires_human_verification"] is True
    assert res_changed["ai_status"] == "likely_changed"

    res_dup = compare_before_after(before, before)
    assert res_dup["ai_status"] == "insufficient_evidence"
    assert res_dup["requires_human_verification"] is True


def test_security_rbac_privacy_and_jurisdiction():
    # Unauthenticated access to private complaints blocked
    r_unauth = client.get("/api/complaints")
    assert r_unauth.status_code == 401

    # Citizen cannot access Copilot, Predictive, Admin, or register as admin
    r_reg = client.post(
        "/api/auth/register",
        json={"name": "Mallory", "email": "mallory@test.in", "password": "password123", "role": "admin"},
    )
    assert r_reg.status_code == 201
    assert r_reg.json()["user"]["role"] == "citizen"

    cit_token, _ = _login("demo@civicsense.in")
    cit_headers = {"Authorization": f"Bearer {cit_token}"}
    assert client.post("/api/copilot", json={"question": "Show critical"}, headers=cit_headers).status_code == 403
    assert client.get("/api/predictive", headers=cit_headers).status_code == 403
    assert client.get("/api/admin", headers=cit_headers).status_code == 403

    # Citizen A only sees their own complaints (never Priya's private Whitefield report)
    cit_complaints = client.get("/api/complaints", headers=cit_headers).json()
    assert all(c["citizen_email"] == "demo@civicsense.in" for c in cit_complaints)

    # Scoped Ward 151 officer only sees Ward 151 / SWD records, NOT Hebbal Roads report
    w151_token, _ = _login("ward151@bbmp.gov.in")
    w151_list = client.get("/api/complaints", headers={"Authorization": f"Bearer {w151_token}"}).json()
    assert all(c["ward"] == "Ward 151 — Koramangala" or c["department_code"] == "SWD" for c in w151_list)

    # Priority override without reason is rejected
    off_token, _ = _login("officer@bbmp.gov.in")
    target_id = w151_list[0]["id"]
    r_no_reason = client.put(
        f"/api/complaints/{target_id}",
        json={"priority_score": 95},
        headers={"Authorization": f"Bearer {off_token}"},
    )
    assert r_no_reason.status_code == 400


def test_10_step_hackathon_demo_scenario():
    """Full end-to-end verification of the 10-step Hackathon Demonstration Scenario."""
    t0 = time.perf_counter()

    # Step 1 & 2: Four citizens submit reports about the SAME pothole in 4 languages (EN, KN, HI, TA)
    # Report 1 (English + photo upload)
    c1_tok, _ = _login("demo@civicsense.in")
    h1 = {"Authorization": f"Bearer {c1_tok}"}
    before_bytes = _make_png_bytes((65, 65, 70), draw_crater=True)
    up_before = client.post(
        "/api/media/upload?kind=image",
        files={"file": ("pothole_before.png", before_bytes, "image/png")},
        headers=h1,
    )
    assert up_before.status_code == 200
    before_url = up_before.json()["url"]

    an1 = client.post(
        "/api/analyze",
        json={
            "title": "Dangerous deep pothole near Koramangala 4th Block school",
            "text": "Deep crater pothole outside school gate causing two-wheelers to skid.",
            "lat": 12.9332,
            "lng": 77.6251,
            "ward": "Ward 151 — Koramangala",
            "image_path": before_url,
            "image_name": "pothole_before.png",
        },
    )
    assert an1.status_code == 200
    an1_data = an1.json()
    assert an1_data["language"]["code"] == "en"
    assert an1_data["category"] == "Potholes"

    sub1 = client.post(
        "/api/complaints",
        json={
            "title": "Dangerous deep pothole near Koramangala 4th Block school",
            "description": "Deep crater pothole outside school gate causing two-wheelers to skid.",
            "translated_text": an1_data["translatedText"],
            "ai_summary": an1_data["summary"],
            "category": an1_data["category"],
            "severity": an1_data["severity"],
            "lat": 12.9332,
            "lng": 77.6251,
            "address": "17th Main, near School Gate, 4th Block Koramangala",
            "ward": "Ward 151 — Koramangala",
            "image_url": before_url,
            "image_insight": an1_data["imageInsight"] or "",
        },
        headers=h1,
    )
    assert sub1.status_code == 201
    comp1 = sub1.json()

    # Reports 2, 3, 4 in Kannada, Hindi, Tamil near the same coordinates
    multilingual_reports = [
        (
            "kiran.kn@civicsense.in",
            "ಶಾಲೆಯ ಹತ್ತಿರ ರಸ್ತೆ ಗುಂಡಿ ಅಪಾಯ",
            "Koramangala 4th block school gate ಹತ್ತಿರ ದೊಡ್ಡ ರಸ್ತೆ ಗುಂಡಿ ಅಪಾಯವಾಗಿದೆ",
            12.9333,
            77.6252,
            "kn",
        ),
        (
            "priya@civicsense.in",
            "स्कूल के पास सड़क पर बड़ा गड्ढा",
            "Koramangala 4th block school gate के पास सड़क पर गहरा गड्ढा है दुर्घटना का खतरा",
            12.9331,
            77.6250,
            "hi",
        ),
        (
            "divya.ta@civicsense.in",
            "பள்ளி அருகில் சாலையில் பெரிய குழி",
            "Koramangala 4th block school gate அருகில் சாலையில் பெரிய குழி விபத்து ஆபத்து",
            12.9334,
            77.6253,
            "ta",
        ),
    ]
    created_ids = [comp1["id"]]
    cluster_ids = set()
    for email, title, desc, lat, lng, expected_lang in multilingual_reports:
        tok, _ = _login(email)
        hdr = {"Authorization": f"Bearer {tok}"}
        an = client.post("/api/analyze", json={"title": title, "text": desc, "lat": lat, "lng": lng, "ward": "Ward 151 — Koramangala", "has_audio": True})
        assert an.status_code == 200
        ad = an.json()
        assert ad["language"]["code"] == expected_lang
        sub = client.post(
            "/api/complaints",
            json={
                "title": title,
                "description": desc,
                "translated_text": ad["translatedText"],
                "audio_transcript": desc,
                "category": "Potholes",
                "severity": "Critical",
                "lat": lat,
                "lng": lng,
                "address": "17th Main, Koramangala 4th Block",
                "ward": "Ward 151 — Koramangala",
            },
            headers=hdr,
        )
        assert sub.status_code == 201
        d = sub.json()
        created_ids.append(d["id"])
        if d.get("incident_id"):
            cluster_ids.add(d["incident_id"])

    # Step 3 & 4: Collective Complaint Intelligence consolidated them into an incident cluster
    assert len(cluster_ids) >= 1
    inc_id = next(iter(cluster_ids))

    # Step 5 & 6: Officer reviews incident, generates draft work order, approves assignment
    off_tok, _ = _login("officer@bbmp.gov.in")
    off_h = {"Authorization": f"Bearer {off_tok}"}
    wo = client.post(f"/api/complaints/{comp1['id']}/workflow", headers=off_h)
    assert wo.status_code == 200
    wo_id = wo.json()["id"]
    assert wo.json()["status"] == "draft_pending_approval"

    dec_wo = client.post(f"/api/work-orders/{wo_id}/decide", json={"decision": "approved"}, headers=off_h)
    assert dec_wo.status_code == 200
    assert dec_wo.json()["status"] == "approved"

    # Step 7 & 8: Work progress updated & Resolution evidence (after photo) uploaded
    after_bytes = _make_png_bytes((115, 120, 125), draw_crater=False)
    up_after = client.post(
        "/api/media/upload?kind=image",
        files={"file": ("pothole_after.png", after_bytes, "image/png")},
        headers=off_h,
    )
    assert up_after.status_code == 200
    after_url = up_after.json()["url"]

    upd = client.put(
        f"/api/complaints/{comp1['id']}",
        json={
            "status": "Resolved",
            "resolution_notes": "Hot-mix asphalt patch completed and compacted.",
            "after_image_url": after_url,
        },
        headers=off_h,
    )
    assert upd.status_code == 200
    upd_data = upd.json()
    assert upd_data["verification"]["requires_human_verification"] is True

    # Step 9: Citizen received notifications
    notifs = client.get("/api/notifications", headers=h1).json()
    assert any(n["complaint_id"] == comp1["id"] for n in notifs)

    # Step 10: Supervisor / Authorised person verifies resolution (human-in-the-loop)
    sup_tok, _ = _login("supervisor@bbmp.gov.in")
    sup_h = {"Authorization": f"Bearer {sup_tok}"}
    ver = client.post(
        f"/api/complaints/{comp1['id']}/verify-resolution",
        json={"verified": True, "note": "Supervisor verified hot-mix repair quality."},
        headers=sup_h,
    )
    assert ver.status_code == 200
    assert ver.json()["human_verified"] is True

    # Verify Authority Copilot works with RAG citations & charts
    cop = client.post(
        "/api/copilot",
        json={"question": "Show critical incidents in my jurisdiction"},
        headers=sup_h,
    )
    assert cop.status_code == 200
    assert len(cop.json()["sources"]) > 0
    assert len(cop.json()["tools_used"]) > 0

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    print(f"10-step E2E scenario completed in {elapsed_ms:.1f}ms (incident #{inc_id}, {len(created_ids)} reports)")
