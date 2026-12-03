"""AI-Powered Resolution Verification: Compare original and resolution photographs,
describe visible differences, check relevance, report confidence & limitations,
and always require human verification before final certification.
"""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageFilter

from ..database import db


def _load_image_array(path_or_bytes: str | bytes, size: tuple[int, int] = (256, 256)) -> tuple[np.ndarray | None, tuple[int, int]]:
    try:
        if isinstance(path_or_bytes, bytes):
            img = Image.open(BytesIO(path_or_bytes)).convert("RGB")
        else:
            p = Path(path_or_bytes)
            if not p.exists():
                return None, (0, 0)
            img = Image.open(p).convert("RGB")
        orig_size = img.size
        img = img.resize(size)
        return np.asarray(img, dtype=np.float32) / 255.0, orig_size
    except Exception:
        return None, (0, 0)


def _edge_map(rgb_arr: np.ndarray) -> np.ndarray:
    img = Image.fromarray((rgb_arr * 255).astype(np.uint8)).convert("L")
    edges = img.filter(ImageFilter.FIND_EDGES)
    return np.asarray(edges, dtype=np.float32) / 255.0


def _color_hist(rgb_arr: np.ndarray, bins: int = 16) -> np.ndarray:
    hists = []
    for ch in range(3):
        h, _ = np.histogram(rgb_arr[:, :, ch], bins=bins, range=(0.0, 1.0))
        hists.append(h.astype(np.float32))
    vec = np.concatenate(hists)
    norm = float(np.linalg.norm(vec))
    return vec / norm if norm > 1e-9 else vec


def _get_verify_thresholds() -> tuple[float, float]:
    min_change = 0.25
    dup_thresh = 0.025
    try:
        r1 = db.query_one("SELECT value FROM app_config WHERE key = 'verify_min_change_score'")
        r2 = db.query_one("SELECT value FROM app_config WHERE key = 'verify_duplicate_threshold'")
        if r1:
            min_change = float(r1["value"])
        if r2:
            dup_thresh = float(r2["value"])
    except Exception:
        pass
    return min_change, dup_thresh


def compare_before_after(
    before_source: str | bytes | None,
    after_source: str | bytes | None,
    category: str = "Roads",
) -> dict[str, Any]:
    """Compare original & resolution images, evaluate relevance, and generate explainable summary."""
    min_change_thresh, dup_thresh = _get_verify_thresholds()
    limitations = [
        "Visual inspection cannot certify subsurface structural integrity or material compaction depth.",
        "Lighting, shadow, or camera angle shifts can affect pixel similarity metrics.",
        "Authorised human verification is mandatory before final closure.",
    ]

    if not after_source:
        return {
            "ai_change_score": 0.0,
            "confidence": 0.35,
            "relevant": False,
            "ai_status": "insufficient_evidence",
            "ai_visual_diff_summary": "Resolution photograph is missing. Please upload an after-repair image for inspection.",
            "limitations": limitations,
            "requires_human_verification": True,
            "metrics": {},
        }

    arr_a, size_a = _load_image_array(after_source)
    if arr_a is None:
        return {
            "ai_change_score": 0.25,
            "confidence": 0.40,
            "relevant": False,
            "ai_status": "uncertain_needs_human_review",
            "ai_visual_diff_summary": "Resolution image could not be decoded cleanly; flagged for manual human inspection.",
            "limitations": limitations,
            "requires_human_verification": True,
            "metrics": {},
        }

    # Check if after image is blank / overly uniform / blurry
    after_std = float(np.std(arr_a))
    if after_std < 0.015 and not before_source:
        return {
            "ai_change_score": 0.05,
            "confidence": 0.45,
            "relevant": False,
            "ai_status": "insufficient_evidence",
            "ai_visual_diff_summary": "Submitted resolution image appears blank or lacks surface texture detail. Request clearer field photo.",
            "limitations": limitations,
            "requires_human_verification": True,
            "metrics": {"after_std": round(after_std, 4)},
        }

    if not before_source:
        return {
            "ai_change_score": 0.42,
            "confidence": 0.58,
            "relevant": True,
            "ai_status": "uncertain_needs_human_review",
            "ai_visual_diff_summary": f"Resolution photo ({size_a[0]}x{size_a[1]}) received, but original complaint photo was unavailable for before/after comparison. Further human verification is recommended.",
            "limitations": limitations,
            "requires_human_verification": True,
            "metrics": {"after_std": round(after_std, 4)},
        }

    arr_b, _ = _load_image_array(before_source)
    if arr_b is None:
        return {
            "ai_change_score": 0.35,
            "confidence": 0.52,
            "relevant": True,
            "ai_status": "uncertain_needs_human_review",
            "ai_visual_diff_summary": "Original complaint image reference could not be inspected pixel-by-pixel against the submitted repair photo. Further human verification is recommended.",
            "limitations": limitations,
            "requires_human_verification": True,
            "metrics": {},
        }

    pixel_mad = float(np.mean(np.abs(arr_a - arr_b)))
    edge_b = _edge_map(arr_b)
    edge_a = _edge_map(arr_a)
    edge_delta = float(np.mean(np.abs(edge_a - edge_b)))

    # Center ROI (50% central region where civic defect & repair typically occur)
    center_delta = float(np.mean(np.abs(arr_a[64:192, 64:192] - arr_b[64:192, 64:192])))

    hb = _color_hist(arr_b)
    ha = _color_hist(arr_a)
    hist_sim = float(np.dot(hb, ha))
    hist_dist = max(0.0, 1.0 - hist_sim)

    change_score = round(
        min(1.0, 0.35 * pixel_mad * 2.2 + 0.30 * edge_delta * 3.0 + 0.20 * center_delta * 2.2 + 0.15 * hist_dist * 2.0),
        3,
    )

    cat_phrase = {
        "Potholes": "a repaired road surface",
        "Roads": "a restored road/footpath surface",
        "Drainage": "a cleared storm-water drain / dry surface",
        "Garbage": "a cleared waste collection area",
        "Water Supply": "a sealed pipeline / dry road surface",
        "Electricity": "restored electrical equipment",
        "Streetlights": "serviced lighting infrastructure",
    }.get(category, "completed field remediation")

    # Relevance & anomaly checks
    if pixel_mad < dup_thresh and hist_sim > 0.985:
        status = "insufficient_evidence"
        relevant = False
        confidence = 0.84
        summary = (
            f"Warning: After-repair image is nearly identical to the original complaint image "
            f"(pixel delta {pixel_mad:.3f}, histogram similarity {hist_sim:.3f}). "
            "Possible duplicate upload — reject evidence or request a new geo-tagged photo."
        )
    elif hist_sim < 0.25 and pixel_mad > 0.55:
        status = "uncertain_needs_human_review"
        relevant = False
        confidence = 0.48
        summary = (
            f"The submitted image differs drastically in colour/scene composition (hist similarity {hist_sim:.2f}) "
            "and may be unrelated or taken from a different location. Human inspection required."
        )
    elif change_score >= min_change_thresh:
        status = "likely_changed"
        relevant = True
        confidence = round(min(0.91, 0.65 + change_score * 0.28), 2)
        summary = (
            f"The submitted image appears to show {cat_phrase} "
            f"(change score {change_score:.2f}, center ROI delta {center_delta:.3f}, edge delta {edge_delta:.3f}). "
            "Further human verification is recommended."
        )
    else:
        status = "uncertain_needs_human_review"
        relevant = True
        confidence = 0.54
        summary = (
            f"Ambiguous visual difference detected (change score {change_score:.2f} < threshold {min_change_thresh:.2f}). "
            "Surface repair cannot be confirmed visually — sent for human inspection."
        )

    return {
        "ai_change_score": change_score,
        "confidence": confidence,
        "relevant": relevant,
        "ai_status": status,
        "ai_visual_diff_summary": summary,
        "limitations": limitations,
        "requires_human_verification": True,
        "metrics": {
            "pixel_mad": round(pixel_mad, 4),
            "center_roi_delta": round(center_delta, 4),
            "edge_delta": round(edge_delta, 4),
            "histogram_similarity": round(hist_sim, 4),
        },
    }
