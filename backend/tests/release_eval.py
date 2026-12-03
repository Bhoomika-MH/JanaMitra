"""Comprehensive AI Evaluation & Performance / Concurrency Benchmark for CivicSense AI."""
from __future__ import annotations

import os
import statistics
import sys
import tempfile
import time
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

_TMP = tempfile.mkdtemp(prefix="civicsense_rel_eval_")
os.environ["CIVICSENSE_ENV"] = "test"
os.environ["SQLITE_PATH"] = str(Path(_TMP) / "rel_eval.db")
os.environ["JWT_SECRET_KEY"] = "release-eval-secret-key-32-bytes-minimum"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.database import db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.ai_engine import (  # noqa: E402
    classify_complaint,
    compute_match_breakdown,
    compute_priority,
    detect_language,
    recommend_department,
    translate_preserving_original,
)
from app.services.vision_verify import compare_before_after  # noqa: E402


def _png_bytes(width: int, height: int, bg: tuple[int, int, int], crater: bool = False) -> bytes:
    img = Image.new("RGB", (width, height), bg)
    if crater:
        ImageDraw.Draw(img).ellipse(
            [width // 4, height // 4, (3 * width) // 4, (3 * height) // 4],
            fill=(15, 15, 18),
            outline=(220, 45, 45),
            width=4,
        )
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def main() -> int:
    tracemalloc.start()
    client = TestClient(app)
    depts = db.query_all("SELECT * FROM departments ORDER BY id")

    # ------------------------------------------------------------------
    # 1. AI EVALUATION (20 multilingual cases including ambiguous inputs)
    # ------------------------------------------------------------------
    eval_cases = [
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
        ("పాఠశాల దగ్గర రోడ్డుపై పెద్ద గుంట ప్రమాదం", "te", "Potholes", "Potholes" if False else "ROADS"),
        # Harder/ambiguous / romanized edge cases to reveal real limitations
        ("Sadak pe bada gaddha hai near bus stop", "hi", "Potholes", "ROADS"),
        ("Current wire fallen near children park gate", "en", "Electricity", "BESCOM"),
        ("Water pipe broke and flood entered road", "en", "Water Supply", "BWSSB"),
        ("Kachra not picked up outside hospital", "hi", "Garbage", "SWM"),
        ("Bad condition since Monday morning please check", "en", "Roads", "ROADS"),
    ]

    lang_ok = cls_ok = dept_ok = 0
    failures: list[str] = []
    for text, exp_lang, exp_cat, exp_dept in eval_cases:
        l_res = detect_language(text)
        tr = translate_preserving_original(text, l_res)
        c_res = classify_complaint(text, tr["translated_text"])
        d_rec = recommend_department(c_res["category"], "Ward 151 — Koramangala", tr["translated_text"], depts, {})
        rec_dept = next((d for d in depts if d["id"] == d_rec["recommended_department_id"]), None)
        got_dept = rec_dept["code"] if rec_dept else ""

        if l_res["code"] == exp_lang:
            lang_ok += 1
        if c_res["category"] == exp_cat:
            cls_ok += 1
        if got_dept == exp_dept:
            dept_ok += 1

        if l_res["code"] != exp_lang or c_res["category"] != exp_cat or got_dept != exp_dept:
            failures.append(
                f"text='{text[:38]}...' exp=({exp_lang},{exp_cat},{exp_dept}) got=({l_res['code']},{c_res['category']},{got_dept})"
            )

    # 2. Semantic + Geospatial Matching (12 pairs)
    cfg = {"weight_semantic": 0.40, "weight_geo": 0.25, "weight_category": 0.15, "weight_time": 0.10, "weight_context": 0.10}
    match_pairs = [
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
        ({"title": "Garbage blackspot Indiranagar", "description": "overflowing waste pile", "category": "Garbage", "lat": 12.9718, "lng": 77.6389, "ward": "Ward 80 — Indiranagar"},
         {"title": "Rotting trash pile 12th Main", "description": "overflowing garbage dump Indiranagar", "category": "Garbage", "lat": 12.9719, "lng": 77.6391, "ward": "Ward 80 — Indiranagar"}, True),
        # Negative controls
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
        ({"title": "Open manhole Shivajinagar", "description": "fall hazard", "category": "Public Safety", "lat": 12.9857, "lng": 77.6057, "ward": "Ward 111 — Shivajinagar"},
         {"title": "Open manhole Hebbal", "description": "fall hazard", "category": "Public Safety", "lat": 13.0358, "lng": 77.5970, "ward": "Ward 21 — Hebbal"}, False),
    ]
    tp = fp = fn = tn = 0
    for a, b, truth in match_pairs:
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

    # 3. Priority + Vision + RAG Citation verification
    pr_low_many = compute_priority(severity="Low", category="Parks", report_count=50, days_open=1)
    pr_crit = compute_priority(severity="Critical", category="Electricity", report_count=4, days_open=2)

    img_before = _png_bytes(640, 480, (68, 70, 74), crater=True)
    img_after = _png_bytes(640, 480, (112, 118, 124), crater=False)
    vis_repaired = compare_before_after(img_before, img_after, category="Roads")
    vis_dup = compare_before_after(img_before, img_before, category="Roads")

    sup_tok = client.post("/api/auth/login", json={"email": "supervisor@bbmp.gov.in", "password": "password123"}).json()["access_token"]
    hsup = {"Authorization": f"Bearer {sup_tok}"}
    cit_tok = client.post("/api/auth/login", json={"email": "demo@civicsense.in", "password": "password123"}).json()["access_token"]
    hcit = {"Authorization": f"Bearer {cit_tok}"}

    cop = client.post("/api/copilot", json={"question": "Show critical incidents and BBMP pothole SLA policy"}, headers=hsup)
    cop_j = cop.json()

    # 4. Performance: Endpoint latency + Image uploads + 36 concurrent requests
    endpoints = [
        ("GET", "/api/health", None, {}),
        ("GET", "/api/stats", None, {}),
        ("POST", "/api/analyze", {"title": "Deep pothole", "text": "Crater near school", "lat": 12.93, "lng": 77.62}, {}),
        ("GET", "/api/complaints", None, hsup),
        ("GET", "/api/geospatial", None, hsup),
        ("GET", "/api/predictive", None, hsup),
        ("GET", "/api/sla/monitor", None, hsup),
        ("POST", "/api/copilot", {"question": "What are SLA escalation rules?"}, hsup),
    ]
    latencies: list[tuple[str, float, float, int]] = []
    for method, path, body, hdrs in endpoints:
        samples = []
        code = 200
        for _ in range(5):
            t0 = time.perf_counter()
            r = client.get(path, headers=hdrs) if method == "GET" else client.post(path, json=body, headers=hdrs)
            samples.append((time.perf_counter() - t0) * 1000.0)
            code = r.status_code
        p50 = statistics.median(samples)
        p95 = max(samples)
        latencies.append((f"{method} {path}", p50, p95, code))

    # Image upload benchmark (~15 KB standard + ~1.5 MB noisy realistic photo)
    small_png = _png_bytes(480, 320, (80, 85, 90), crater=True)
    large_noisy = os.urandom(900_000)
    large_img = Image.frombytes("RGB", (600, 500), large_noisy)
    large_buf = BytesIO()
    large_img.save(large_buf, format="PNG")
    large_png = large_buf.getvalue()

    t0 = time.perf_counter()
    r_sm = client.post("/api/media/upload?kind=image", files={"file": ("small.png", small_png, "image/png")}, headers=hcit)
    sm_ms = (time.perf_counter() - t0) * 1000.0

    t0 = time.perf_counter()
    r_lg = client.post("/api/media/upload?kind=image", files={"file": ("large.png", large_png, "image/png")}, headers=hcit)
    lg_ms = (time.perf_counter() - t0) * 1000.0

    # Concurrent read/write test (12 workers x 36 requests)
    def _worker(i: int) -> tuple[int, float]:
        t_start = time.perf_counter()
        resp = client.get("/api/stats") if i % 2 == 0 else client.get("/api/complaints/my", headers=hcit)
        return resp.status_code, (time.perf_counter() - t_start) * 1000.0

    t_conc0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=12) as pool:
        conc_res = list(pool.map(_worker, range(36)))
    conc_total_ms = (time.perf_counter() - t_conc0) * 1000.0
    conc_ok = sum(1 for sc, _ in conc_res if sc == 200)
    conc_p95 = sorted(ms for _, ms in conc_res)[int(0.95 * len(conc_res)) - 1]

    cur_mem, peak_mem = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    print("=== CivicSense AI Release & Evaluation Report ===")
    print(f"Multilingual Detection (20 cases incl. Romanized): {lang_ok}/{len(eval_cases)} ({lang_ok/len(eval_cases)*100:.1f}%)")
    print(f"Classification Accuracy (20 cases):               {cls_ok}/{len(eval_cases)} ({cls_ok/len(eval_cases)*100:.1f}%)")
    print(f"Department Routing Accuracy (20 cases):           {dept_ok}/{len(eval_cases)} ({dept_ok/len(eval_cases)*100:.1f}%)")
    print(f"Observed Edge/Failure Cases ({len(failures)}):")
    for f in failures:
        print(f"  - {f}")
    prec = tp / max(1, tp + fp)
    rec = tp / max(1, tp + fn)
    print(f"Collective Matching (12 pairs): TP={tp} FP={fp} FN={fn} TN={tn} | Precision={prec:.2f}, Recall={rec:.2f}")
    print(f"Priority Guardrail: Low+50reports -> {pr_low_many['score']} ({pr_low_many['level']}); Critical Elec -> {pr_crit['score']} ({pr_crit['level']})")
    print(f"Vision Verification: Repaired={vis_repaired['ai_status']} ({vis_repaired['ai_change_score']}); Duplicate={vis_dup['ai_status']} ({vis_dup['ai_change_score']})")
    print(f"RAG Copilot Citations: {len(cop_j.get('sources', []))} sources, tools={cop_j.get('tools_used', [])}")
    print("Measured API Latencies (5 samples each):")
    for ep, p50, p95, code in latencies:
        print(f"  {ep:<26} HTTP {code} | p50={p50:6.2f} ms | p95={p95:6.2f} ms")
    print(f"Image Upload: Small ({len(small_png)//1024} KB)->HTTP {r_sm.status_code} ({sm_ms:.1f} ms); Large ({len(large_png)//1024} KB)->HTTP {r_lg.status_code} ({lg_ms:.1f} ms)")
    print(f"Concurrency (12 workers, 36 reqs): {conc_ok}/36 HTTP 200 in {conc_total_ms:.1f} ms (p95={conc_p95:.2f} ms)")
    print(f"Python Traced Memory: current={cur_mem/(1024*1024):.2f} MB, peak={peak_mem/(1024*1024):.2f} MB")
    print(f"DB Slow Queries (>100ms): {len(db.slow_queries)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
