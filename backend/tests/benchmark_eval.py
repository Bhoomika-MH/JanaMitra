"""Measured evaluation benchmark for CivicSense AI (classification, multilingual, matching P/R, routing, latency)."""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="civicsense_bench_")
os.environ["CIVICSENSE_ENV"] = "test"
os.environ["SQLITE_PATH"] = str(Path(_TMP) / "bench.db")
os.environ["JWT_SECRET_KEY"] = "benchmark-secret-key-32-bytes-minimum"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.database import db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.ai_engine import (  # noqa: E402
    classify_complaint,
    compute_match_breakdown,
    detect_language,
    recommend_department,
    translate_preserving_original,
)


def main() -> None:
    # 1. Multilingual + Classification + Department Routing evaluation (15 test cases across 5 languages)
    cases = [
        ("Deep pothole near school gate causing accidents", "en", "Potholes", "ROADS"),
        ("Waterlogging and sewage drain overflow on 80ft road", "en", "Drainage", "SWD"),
        ("Potable water pipeline burst leaking on street", "en", "Water Supply", "BWSSB"),
        ("BESCOM transformer sparking dangerously with outage", "en", "Electricity", "BESCOM"),
        ("Garbage dump overflowing for 4 days near market", "en", "Garbage", "SWM"),
        ("Four streetlights dark and unlit at night", "en", "Streetlights", "LIGHTS"),
        ("Fallen tree branch blocking park walkway", "en", "Parks", "PARKS"),
        ("Open sewage manhole in market lane unsafe", "en", "Public Safety", "SAFETY"),
        ("ಶಾಲೆಯ ಹತ್ತಿರ ದೊಡ್ಡ ರಸ್ತೆ ಗುಂಡಿ ಅಪಾಯ", "kn", "Potholes", "ROADS"),
        ("ಮಳೆ ನೀರು ಚರಂಡಿ ತುಂಬಿದೆ ರಸ್ತೆಯಲ್ಲಿ ನಿಂತಿದೆ", "kn", "Drainage", "SWD"),
        ("सड़क पर बड़ा गड्ढा है दुर्घटना का खतरा", "hi", "Potholes", "ROADS"),
        ("नाला ओवरफ्लो हो रहा है गंदा पानी सड़क पर है", "hi", "Drainage", "SWD"),
        ("பள்ளி அருகில் சாலையில் பெரிய குழி ஆபத்து", "ta", "Potholes", "ROADS"),
        ("குடிநீர் குழாய் கசிவு சாலையில் தண்ணீர்", "ta", "Water Supply", "BWSSB"),
        ("పాఠశాల దగ్గర రోడ్డుపై పెద్ద గుంట ప్రమాదం", "te", "Potholes", "ROADS"),
    ]

    depts = db.query_all("SELECT * FROM departments ORDER BY id")
    lang_ok = 0
    cls_ok = 0
    dept_ok = 0
    for text, exp_lang, exp_cat, exp_dept in cases:
        l_res = detect_language(text)
        if l_res["code"] == exp_lang:
            lang_ok += 1
        tr = translate_preserving_original(text, l_res)
        c_res = classify_complaint(text, tr["translated_text"])
        if c_res["category"] == exp_cat:
            cls_ok += 1
        d_rec = recommend_department(c_res["category"], "Ward 151 — Koramangala", tr["translated_text"], depts, {})
        rec_dept_obj = next((d for d in depts if d["id"] == d_rec["recommended_department_id"]), None)
        if rec_dept_obj and rec_dept_obj["code"] == exp_dept:
            dept_ok += 1

    # 2. Collective Matching Precision / Recall on 10 labelled pairs (5 true duplicates, 5 non-duplicates)
    cfg = {"weight_semantic": 0.40, "weight_geo": 0.25, "weight_category": 0.15, "weight_time": 0.10, "weight_context": 0.10}
    pairs = [
        # True positives
        ({"title": "Deep pothole near school", "description": "pothole crater road", "category": "Potholes", "lat": 12.9332, "lng": 77.6251, "ward": "Ward 151 — Koramangala"},
         {"title": "ಶಾಲೆಯ ಹತ್ತಿರ ರಸ್ತೆ ಗುಂಡಿ", "translated_text": "school near road pothole", "description": "school near road pothole", "category": "Potholes", "lat": 12.9333, "lng": 77.6252, "ward": "Ward 151 — Koramangala"}, True),
        ({"title": "Drain overflow at Sony World", "description": "blocked storm drain waterlogging", "category": "Drainage", "lat": 12.9364, "lng": 77.6266, "ward": "Ward 151 — Koramangala"},
         {"title": "नाला ओवरफ्लो सोनी वर्ल्ड", "translated_text": "drain overflow near Sony World", "description": "drain overflow near Sony World", "category": "Drainage", "lat": 12.9365, "lng": 77.6268, "ward": "Ward 151 — Koramangala"}, True),
        ({"title": "BESCOM transformer sparks", "description": "transformer sparking power outage", "category": "Electricity", "lat": 12.9279, "lng": 77.6762, "ward": "Ward 150 — Bellandur"},
         {"title": "Voltage surge transformer EcoSpace", "description": "transformer sparking power outage EcoSpace", "category": "Electricity", "lat": 12.9281, "lng": 77.6764, "ward": "Ward 150 — Bellandur"}, True),
        ({"title": "Streetlights dark CMH Road", "description": "four street lights unlit dark", "category": "Streetlights", "lat": 12.9784, "lng": 77.6408, "ward": "Ward 80 — Indiranagar"},
         {"title": "Broken lamp poles CMH", "description": "streetlights dark unlit CMH Road", "category": "Streetlights", "lat": 12.9786, "lng": 77.6410, "ward": "Ward 80 — Indiranagar"}, True),
        ({"title": "Water pipe burst HSR", "description": "clean drinking water pipe leak", "category": "Water Supply", "lat": 12.9121, "lng": 77.6446, "ward": "Ward 174 — HSR Layout"},
         {"title": "Pipeline leak 27th Main HSR", "description": "drinking water pipe leak 27th Main", "category": "Water Supply", "lat": 12.9122, "lng": 77.6448, "ward": "Ward 174 — HSR Layout"}, True),
        # True negatives (far apart OR different problem at same spot)
        ({"title": "Deep pothole near school", "description": "pothole crater road", "category": "Potholes", "lat": 12.9332, "lng": 77.6251, "ward": "Ward 151 — Koramangala"},
         {"title": "Deep pothole near school", "description": "pothole crater road", "category": "Potholes", "lat": 13.0358, "lng": 77.5970, "ward": "Ward 21 — Hebbal"}, False),
        ({"title": "Deep pothole near school", "description": "pothole crater road", "category": "Potholes", "lat": 12.9332, "lng": 77.6251, "ward": "Ward 151 — Koramangala"},
         {"title": "Park bench needs paint", "description": "garden bench slight paint", "category": "Parks", "lat": 12.9332, "lng": 77.6251, "ward": "Ward 151 — Koramangala"}, False),
        ({"title": "Garbage overflow Whitefield", "description": "waste dump market", "category": "Garbage", "lat": 12.9698, "lng": 77.7499, "ward": "Ward 84 — Whitefield"},
         {"title": "Transformer sparking Bellandur", "description": "transformer spark outage", "category": "Electricity", "lat": 12.9279, "lng": 77.6762, "ward": "Ward 150 — Bellandur"}, False),
        ({"title": "Water pipe leak HSR", "description": "pipeline leak", "category": "Water Supply", "lat": 12.9121, "lng": 77.6446, "ward": "Ward 174 — HSR Layout"},
         {"title": "Water pipe leak Malleshwaram", "description": "pipeline leak", "category": "Water Supply", "lat": 13.0031, "lng": 77.5684, "ward": "Ward 65 — Malleshwaram"}, False),
        ({"title": "Streetlight dark Indiranagar", "description": "lamp off", "category": "Streetlights", "lat": 12.9784, "lng": 77.6408, "ward": "Ward 80 — Indiranagar"},
         {"title": "Garbage bin overflowing", "description": "trash litter", "category": "Garbage", "lat": 12.9785, "lng": 77.6409, "ward": "Ward 80 — Indiranagar"}, False),
    ]
    tp = fp = fn = tn = 0
    for a, b, truth in pairs:
        m = compute_match_breakdown(a, b, cfg)["M"]
        pred = m >= 0.68
        if pred and truth:
            tp += 1
        elif pred and not truth:
            fp += 1
        elif not pred and truth:
            fn += 1
        else:
            tn += 1
    precision = tp / max(1, tp + fp)
    recall = tp / max(1, tp + fn)

    # 3. API Endpoint Latency Benchmark
    client = TestClient(app)
    tok = client.post("/api/auth/login", json={"email": "officer@bbmp.gov.in", "password": "password123"}).json()["access_token"]
    hdr = {"Authorization": f"Bearer {tok}"}

    endpoints = [
        ("GET", "/api/health", None),
        ("POST", "/api/analyze", {"title": "Pothole", "text": "Deep pothole near school gate", "lat": 12.93, "lng": 77.62}),
        ("GET", "/api/stats", None),
        ("GET", "/api/geospatial", None),
        ("GET", "/api/predictive", None),
        ("POST", "/api/copilot", {"question": "Show critical incidents in my jurisdiction"}),
    ]
    latencies: list[tuple[str, float, int]] = []
    for method, path, body in endpoints:
        t0 = time.perf_counter()
        if method == "GET":
            r = client.get(path, headers=hdr)
        else:
            r = client.post(path, json=body, headers=hdr)
        ms = (time.perf_counter() - t0) * 1000.0
        latencies.append((f"{method} {path}", ms, r.status_code))

    print("=== CivicSense AI Measured Evaluation Report ===")
    print(f"Multilingual Language Detection (15 cases, 5 langs): {lang_ok}/{len(cases)} ({lang_ok/len(cases)*100:.1f}%)")
    print(f"Category Classification Accuracy (15 cases):        {cls_ok}/{len(cases)} ({cls_ok/len(cases)*100:.1f}%)")
    print(f"Department Routing Accuracy (15 cases):             {dept_ok}/{len(cases)} ({dept_ok/len(cases)*100:.1f}%)")
    print(f"Collective Matching (10 pairs): Precision={precision:.2f}, Recall={recall:.2f} (TP={tp}, FP={fp}, FN={fn}, TN={tn})")
    print("Measured API Latencies:")
    for ep, ms, code in latencies:
        print(f"  {ep:<30} -> HTTP {code} in {ms:.2f} ms")


if __name__ == "__main__":
    main()
