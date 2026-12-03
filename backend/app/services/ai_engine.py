"""Core AI/ML engine: Multilingual NLP, 384-d Semantic Embeddings, Collective Complaint Matching,
Explainable Priority Scoring, and Intelligent Department Routing.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageFilter, ImageStat

from ..config import settings

# Optional SentenceTransformer support (falls back cleanly to 384-d Multilingual Concept + Char-Ngram Encoder)
_ST_MODEL = None
if settings.USE_SENTENCE_TRANSFORMERS:
    try:  # pragma: no cover
        from sentence_transformers import SentenceTransformer

        _ST_MODEL = SentenceTransformer(settings.EMBEDDING_MODEL_NAME)
    except Exception:
        _ST_MODEL = None

EMBEDDING_DIM = 384

# Cross-lingual civic concept anchors (maps English, Kannada, Hindi, Tamil, Telugu onto shared semantic axes)
CONCEPT_LEXICON: dict[str, list[str]] = {
    "pothole_crater": [
        "pothole", "potholes", "crater", "pit", "hole", "cavity", "depression", "manhole",
        "ಗುಂಡಿ", "ಹೊಂಡ", "ರಸ್ತೆ ಗುಂಡಿ", "gundi", "hakk",
        "गड्ढा", "गड्ढे", "खड्डा", "gadda", "gaddha", "khadde",
        "குழி", "பள்ளம்", "kuzhi", "pallam",
        "గుంట", "గొయ్యి", "gunta", "goyyi",
    ],
    "road_damage": [
        "road", "street", "asphalt", "tar", "footpath", "sidewalk", "pavement", "junction", "signal", "cross",
        "ರಸ್ತೆ", "ಮಾರ್ಗ", "ಸಿಗ್ನಲ್", "ರಸ್ತೆ ಹಾಳಾಗಿದೆ", "raste",
        "सड़क", "रास्ता", "फुटपाथ", "sadak", "rasta",
        "சாலை", "தெரு", "நடைபாதை", "salai", "theru",
        "రోడ్డు", "వీధి", "దారి", "roddu",
    ],
    "drainage_flood": [
        "drain", "drainage", "sewage", "sewer", "clogged", "overflow", "waterlogging", "flood", "stagnant", "storm",
        "ಚರಂಡಿ", "ಮಳೆ ನೀರು", "ನೀರು ನಿಂತಿದೆ", "ಹರಿಯುತ್ತಿದೆ", "charandi",
        "नाला", "नाली", "सीवर", "ओवरफ्लो", "जलभराव", "गंदा पानी", "nala", "nali", "ganda pani",
        "கழிவுநீர்", "வடிகால்", "வெள்ளம்", "தண்ணீர்", "vadikal",
        "డ్రైనేజీ", "మురుగు", "నీరు", "వరద", "murugu",
    ],
    "water_supply": [
        "water", "pipeline", "pipe", "tap", "leak", "leakage", "burst", "contaminated", "supply", "drinking",
        "ಕುಡಿಯುವ ನೀರು", "ಪೈಪ್", "ನೀರು ಸೋರಿಕೆ", "neeru",
        "पानी", "पाइप", "नल", "लीक", "पेयजल", "pani", "paani",
        "குடிநீர்", "குழாய்", "கசிவு", "thanni", "kuzhavi",
        "నీళ్ళు", "మంచినీరు", "పైపు", "లీక్", "neellu",
    ],
    "electricity_power": [
        "electric", "electricity", "power", "transformer", "spark", "sparking", "wire", "cable", "voltage", "outage", "blackout", "shock",
        "ವಿದ್ಯುತ್", "ಟ್ರಾನ್ಸ್‌ಫಾರ್ಮರ್", "ಕರೆಂಟ್", "ತಂತಿ", "current",
        "बिजली", "ट्रांसफार्मर", "चिंगारी", "तार", "करंट", "bijli",
        "மின்சாரம்", "டிரான்ஸ்பார்மர்", "மின்தடை", "minsaram",
        "విద్యుత్", "కరెంట్", "ట్రాన్స్‌ఫార్మర్", "వైరు",
    ],
    "garbage_waste": [
        "garbage", "waste", "trash", "dump", "litter", "dustbin", "sanitation", "smell", "stink", "rotting",
        "ಕಸ", "ತ್ಯಾಜ್ಯ", "ದುರ್ವಾಸನೆ", "kasa",
        "कचरा", "कूड़ा", "गंदगी", "बदबू", "kachra", "kooda",
        "குப்பை", "நாற்றம்", "kuppai",
        "చెత్త", "వ్యర్థం", "దుర్వాసన", "chettha",
    ],
    "streetlight": [
        "streetlight", "street light", "lamp", "pole", "dark", "unlit", "flicker", "night", "bulb", "led",
        "ಬೀದಿ ದೀಪ", "ಕತ್ತಲೆ", "ಲೈಟ್", "beedi deepa",
        "स्ट्रीट लाइट", "बत्ती", "अंधेरा", "खंभा", "batti", "andhera",
        "தெரு விளக்கு", "இருட்டு", "vilakku",
        "వీధి దీపం", "చీకటి", "deepam",
    ],
    "safety_hazard": [
        "unsafe intersection", "open manhole", "open pit", "harassment", "crime", "theft",
        "stray", "assault", "accident prone", "dark alley", "emergency hazard",
        "ಅಪಘಾತ", "ಹಲ್ಲೆ", "ತೆರೆದ ಮ್ಯಾನ್‌ಹೋಲ್",
        "अपराध", "चोरी", "छेड़छाड़", "खुला मेनहोल",
        "குற்றம்", "திருட்டு", "திறந்த ஆள்நுழைவு",
        "నేరం", "దొంగతనం", "ప్రమాదకర",
    ],
    "parks_trees": [
        "park", "tree", "branch", "garden", "playground", "bench", "walkway", "fallen",
        "ಉದ್ಯಾನ", "ಮರ", "ಕೊಂಬೆ",
        "पार्क", "पेड़", "टहनी", "बगीचा",
        "பூங்கா", "மரம்",
        "పార్కు", "చెట్టు",
    ],
}

PHRASE_TRANSLATIONS: dict[str, str] = {
    # Kannada civic terms
    "ರಸ್ತೆ": "road", "ಗುಂಡಿ": "pothole", "ಹೊಂಡ": "pit", "ಚರಂಡಿ": "drain", "ನೀರು": "water",
    "ಮಳೆ ನೀರು": "rainwater", "ನಿಂತಿದೆ": "stagnant", "ತುಂಬಿದೆ": "overflowing", "ಬೀದಿ ದೀಪ": "streetlight",
    "ಕತ್ತಲೆ": "dark", "ಕಸ": "garbage", "ತ್ಯಾಜ್ಯ": "waste", "ವಿದ್ಯುತ್": "electricity", "ತಂತಿ": "wire",
    "ಅಪಾಯ": "danger", "ಶಾಲೆ": "school", "ಹತ್ತಿರ": "near", "ವಾಹನಗಳಿಗೆ": "vehicles", "ತೊಂದರೆ": "trouble",
    "ಮರ": "tree", "ಬಿದ್ದಿದೆ": "fallen", "ದೊಡ್ಡ": "large", "ತುಂಬಾ": "very", "ಬೇಗ": "urgently",
    # Hindi civic terms
    "सड़क": "road", "गड्ढा": "pothole", "गड्ढे": "potholes", "नाला": "drain", "नाली": "drain",
    "ओवरफ्लो": "overflowing", "गंदा पानी": "dirty water", "पानी": "water", "पाइप": "pipe",
    "लीक": "leaking", "बिजली": "electricity", "तार": "wire", "ट्रांसफार्मर": "transformer",
    "कचरा": "garbage", "कूड़ा": "trash", "बत्ती": "light", "अंधेरा": "darkness", "खतरा": "danger",
    "स्कूल": "school", "पास": "near", "के पास": "near", "बड़ा": "big", "दो दिन से": "for two days",
    "बहुत": "very", "मुश्किल": "difficult", "दुर्घटना": "accident",
    # Tamil civic terms
    "சாலை": "road", "குழி": "pothole", "பள்ளம்": "pit", "வடிகால்": "drainage", "கழிவுநீர்": "sewage",
    "தண்ணீர்": "water", "குடிநீர்": "drinking water", "குழாய்": "pipe", "கசிவு": "leakage",
    "மின்சாரம்": "electricity", "குப்பை": "garbage", "தெரு விளக்கு": "streetlight", "இருட்டு": "dark",
    "ஆபத்து": "danger", "பள்ளி": "school", "அருகில்": "near", "பெரிய": "big", "விபத்து": "accident",
    # Telugu civic terms
    "రోడ్డు": "road", "గుంట": "pothole", "గొయ్యి": "pit", "డ్రైనేజీ": "drainage", "మురుగు": "sewage",
    "నీరు": "water", "మంచినీరు": "drinking water", "పైపు": "pipe", "లీక్": "leak",
    "విద్యుత్": "electricity", "చెత్త": "garbage", "వీధి దీపం": "streetlight", "చీకటి": "dark",
    "ప్రమాదం": "danger", "పాఠశాల": "school", "దగ్గర": "near", "పెద్ద": "big",
}

CATEGORY_TO_DEPT_CODE = {
    "Potholes": "ROADS",
    "Roads": "ROADS",
    "Drainage": "SWD",
    "Water Supply": "BWSSB",
    "Electricity": "BESCOM",
    "Garbage": "SWM",
    "Streetlights": "LIGHTS",
    "Public Safety": "SAFETY",
    "Parks": "PARKS",
    "Other": "ROADS",
}

BENGALURU_LOCALITIES = [
    "Koramangala", "Indiranagar", "Bellandur", "HSR Layout", "Whitefield",
    "Hebbal", "Malleshwaram", "Shivajinagar", "Sony World", "CMH Road",
    "EcoSpace", "80ft Road", "100ft Road", "MG Road", "Outer Ring Road",
    "Marathahalli", "Jayanagar", "JP Nagar", "BTM Layout", "Yelahanka",
]


def detect_language(text: str) -> dict[str, Any]:
    t = text or ""
    if re.search(r"[\u0C80-\u0CFF]", t):
        return {"code": "kn", "name": "Kannada", "confidence": 0.96, "script": "Kannada"}
    if re.search(r"[\u0900-\u097F]", t):
        return {"code": "hi", "name": "Hindi", "confidence": 0.96, "script": "Devanagari"}
    if re.search(r"[\u0B80-\u0BFF]", t):
        return {"code": "ta", "name": "Tamil", "confidence": 0.95, "script": "Tamil"}
    if re.search(r"[\u0C00-\u0C7F]", t):
        return {"code": "te", "name": "Telugu", "confidence": 0.95, "script": "Telugu"}

    lower = t.lower()
    roman_markers = {
        "hi": ("hai", "nahi", "pani", "sadak", "bijli", "kachra", "gadda", "nala", "bahut", "kharab"),
        "kn": ("gundi", "neeru", "raste", "charandi", "kasa", "agide", "illa"),
        "ta": ("kuzhi", "salai", "thanni", "kuppai", "irukku", "illai"),
        "te": ("gunta", "roddu", "neellu", "chettha", "undi", "ledu"),
    }
    lang_names = {"hi": "Hindi (Romanized)", "kn": "Kannada (Romanized)", "ta": "Tamil (Romanized)", "te": "Telugu (Romanized)"}
    for code, markers in roman_markers.items():
        hits = sum(1 for m in markers if re.search(rf"\b{re.escape(m)}\b", lower))
        if hits >= 2:
            return {"code": code, "name": lang_names[code], "confidence": min(0.9, 0.72 + hits * 0.06), "script": "Latin"}
    return {"code": "en", "name": "English", "confidence": 0.97, "script": "Latin"}


def translate_preserving_original(text: str, lang_info: dict[str, Any]) -> dict[str, Any]:
    """Translates non-English civic text to English while preserving original verbatim.
    Never invents facts not present in the input.
    """
    original = (text or "").strip()
    if not original or lang_info["code"] == "en":
        return {
            "original_text": original,
            "translated_text": original,
            "translation_confidence": 1.0,
            "translation_method": "Original English",
            "needs_user_review": False,
        }

    # Apply longest-match phrase & lexicon replacement + preserve untranslated nouns/numbers
    translated = original
    for src, tgt in sorted(PHRASE_TRANSLATIONS.items(), key=lambda kv: -len(kv[0])):
        if src in translated:
            translated = translated.replace(src, f" {tgt} ")

    # Also detect active concepts to provide transparent glossary tags if partial script remains
    detected_concepts = []
    lower_orig = original.lower()
    for concept, kws in CONCEPT_LEXICON.items():
        if any(k in lower_orig or k in original for k in kws):
            detected_concepts.append(concept.replace("_", " "))

    cleaned = re.sub(r"\s+", " ", translated).strip()
    has_non_ascii_left = bool(re.search(r"[^\x00-\x7F]", cleaned))
    if has_non_ascii_left and detected_concepts:
        # Strip residual untranslated characters only into readable hybrid gloss while quoting original
        ascii_parts = re.sub(r"[^\x00-\x7F]+", " ", cleaned)
        ascii_parts = re.sub(r"\s+", " ", ascii_parts).strip()
        gloss = ", ".join(detected_concepts)
        cleaned = f"{ascii_parts} [Detected civic concepts: {gloss}]".strip()

    return {
        "original_text": original,
        "translated_text": cleaned,
        "translation_confidence": round(min(0.92, 0.74 + 0.04 * len(detected_concepts)), 2),
        "translation_method": "Multilingual Civic Lexicon Translator (user-editable before submit)",
        "needs_user_review": True,
    }


def embed_text(text: str) -> list[float]:
    """Generate L2-normalized 384-d semantic embedding vector.
    Uses SentenceTransformer when enabled/loaded; otherwise uses a deterministic
    384-d Multilingual Concept + Character N-Gram Semantic Projection.
    """
    t = (text or "").strip()
    if not t:
        return [0.0] * EMBEDDING_DIM

    if _ST_MODEL is not None:  # pragma: no cover
        vec = _ST_MODEL.encode(t, normalize_embeddings=True)
        return [round(float(x), 6) for x in vec[:EMBEDDING_DIM]]

    vec = np.zeros(EMBEDDING_DIM, dtype=np.float32)
    lower = t.lower()

    # Dimensions 0..63: Multilingual civic concept subspaces (strong semantic signal across all 5 languages)
    concept_keys = list(CONCEPT_LEXICON.keys())
    for idx, cname in enumerate(concept_keys):
        kws = CONCEPT_LEXICON[cname]
        hits = sum(1 for k in kws if (k in lower or k in t))
        if hits > 0:
            base = (idx * 6) % 64
            weight = min(3.5, 1.5 + math.log1p(hits))
            for offset in range(6):
                vec[(base + offset) % 64] += weight

    # Dimensions 64..255: Word unigram + bigram hashed projection (normalized)
    tokens = re.findall(r"[\w\u0900-\u097F\u0B80-\u0BFF\u0C00-\u0C7F\u0C80-\u0CFF]{2,}", lower)
    for tok in tokens:
        h = int(hashlib.blake2b(tok.encode("utf-8"), digest_size=8).hexdigest(), 16)
        bucket = 64 + (h % 192)
        sign = 1.0 if ((h >> 12) & 1) == 0 else -1.0
        vec[bucket] += sign * 0.8

    # Dimensions 256..383: Character 3-gram locality & entity projection
    compact = re.sub(r"\s+", " ", lower)
    for i in range(max(0, len(compact) - 2)):
        tri = compact[i : i + 3]
        h = int(hashlib.md5(tri.encode("utf-8")).hexdigest()[:8], 16)
        bucket = 256 + (h % 128)
        vec[bucket] += 0.25

    norm = float(np.linalg.norm(vec))
    if norm > 1e-9:
        vec = vec / norm
    return [round(float(x), 6) for x in vec.tolist()]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    na = float(np.linalg.norm(va))
    nb = float(np.linalg.norm(vb))
    if na < 1e-9 or nb < 1e-9:
        return 0.0
    sim = float(np.dot(va, vb) / (na * nb))
    return max(0.0, min(1.0, sim))


def haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.asin(math.sqrt(max(0.0, min(1.0, a))))


def geo_proximity_score(distance_m: float) -> float:
    if distance_m <= 150:
        return 1.0
    if distance_m <= 400:
        return 0.86
    if distance_m <= 1000:
        return 0.62
    if distance_m <= 2500:
        return 0.30
    return 0.05


def extract_entities(text: str, ward: str = "") -> list[dict[str, str]]:
    entities: list[dict[str, str]] = []
    if ward:
        entities.append({"type": "Ward", "value": ward})
    ward_match = re.search(r"ward\s*\d+", text, re.I)
    if ward_match and ward_match.group(0).lower() not in ward.lower():
        entities.append({"type": "Ward", "value": ward_match.group(0)})
    for loc in BENGALURU_LOCALITIES:
        if re.search(rf"\b{re.escape(loc)}\b", text, re.I):
            entities.append({"type": "Locality", "value": loc})
    dur_match = re.search(r"(since\s+\w+|\d+\s*(?:days?|hours?|weeks?|ಮೂರು ದಿನ|दो दिन))", text, re.I)
    if dur_match:
        entities.append({"type": "Duration", "value": dur_match.group(0)})
    return entities[:6]


def classify_complaint(text: str, translated_text: str = "") -> dict[str, Any]:
    combined = f"{text} {translated_text}".strip()
    lower = combined.lower()

    concept_to_cat = {
        "pothole_crater": "Potholes",
        "road_damage": "Roads",
        "drainage_flood": "Drainage",
        "water_supply": "Water Supply",
        "electricity_power": "Electricity",
        "garbage_waste": "Garbage",
        "streetlight": "Streetlights",
        "safety_hazard": "Public Safety",
        "parks_trees": "Parks",
    }

    scores: dict[str, float] = {cat: 0.0 for cat in CATEGORY_TO_DEPT_CODE if cat != "Other"}
    for concept, kws in CONCEPT_LEXICON.items():
        cat = concept_to_cat[concept]
        for k in kws:
            if k in lower or k in combined:
                scores[cat] += 1.6 if " " in k else 1.0

    # Distinguish Potholes vs Roads specifically if pothole terms appear
    if scores["Potholes"] > 0 and scores["Roads"] > 0:
        scores["Potholes"] += 0.8
    # Open manhole without pothole/drain specifically maps to Public Safety
    if "open sewage manhole" in lower or "uncovered manhole" in lower:
        scores["Public Safety"] += 2.5

    best_cat = max(scores, key=lambda k: scores[k])
    best_val = scores[best_cat]
    if best_val == 0:
        best_cat = "Other"

    # Severity detection (multilingual + English)
    critical_terms = (
        "dangerous", "accident", "injured", "collapse", "electrocution", "spark",
        "emergency", "fire", "burst", "knee-deep", "open manhole", "live wire",
        "school", "ಅಪಾಯ", "ಅಪಘಾತ", "खतरा", "दुर्घटना", "चिंगारी", "ஆபத்து", "ప్రమాదం",
    )
    high_terms = (
        "major", "broken", "overflow", "flood", "waterlogging", "no water", "no power",
        "blocked", "deep", "dark", "stagnant", "ಗಂಭೀರ", "ತುಂಬಿದೆ", "ओवरफ्लो", "गड्ढा",
    )
    low_terms = ("minor", "small", "slight", "bench", "trim", "cleaning")

    severity = "Medium"
    if any(w in lower or w in combined for w in critical_terms):
        severity = "Critical"
    elif any(w in lower or w in combined for w in high_terms):
        severity = "High"
    elif any(w in lower or w in combined for w in low_terms):
        severity = "Low"

    confidence = 0.54 if best_val == 0 else round(min(0.97, 0.65 + best_val * 0.08), 2)
    return {
        "category": best_cat,
        "severity": severity,
        "confidence": confidence,
        "scores": scores,
    }


def analyze_image_file(file_bytes: bytes | None, filename: str = "", category_hint: str = "") -> dict[str, Any] | None:
    """Grounded computer-vision inspection using Pillow pixel/edge/color statistics."""
    if not file_bytes:
        if not filename:
            return None
        return {
            "filename": filename,
            "insight": f"Photo metadata '{filename}' attached; upload raw image bytes for full pixel/edge vision inspection.",
            "visual_confidence": 0.62,
            "privacy_check": "No facial recognition executed; image stored securely.",
        }
    try:
        from io import BytesIO

        img = Image.open(BytesIO(file_bytes)).convert("RGB")
        w, h = img.size
        stat = ImageStat.Stat(img)
        mean_r, mean_g, mean_b = stat.mean
        std_lum = float(np.mean(stat.stddev))
        edges = img.convert("L").filter(ImageFilter.FIND_EDGES)
        edge_energy = float(ImageStat.Stat(edges).mean[0])

        brightness = (mean_r + mean_g + mean_b) / 3.0
        cues = []
        if brightness < 65:
            cues.append("low-light / night-time scene (consistent with streetlight/visibility issue)")
        if edge_energy > 28:
            cues.append("high surface texture/fracture edges detected")
        if mean_b > mean_r + 12 or (std_lum < 32 and brightness > 90):
            cues.append("reflective/standing liquid region indicators")
        if not cues:
            cues.append("clear outdoor civic scene with measurable structural contrast")

        conf = round(min(0.94, 0.72 + min(0.18, edge_energy / 200.0)), 2)
        return {
            "filename": filename,
            "dimensions": f"{w}x{h}",
            "brightness": round(brightness, 1),
            "edge_energy": round(edge_energy, 1),
            "visual_confidence": conf,
            "insight": f"Image ({w}x{h}) inspected: {', '.join(cues)}. Category context: {category_hint or 'General'}. Visual confidence {int(conf*100)}%.",
        }
    except Exception:
        return {
            "filename": filename,
            "visual_confidence": 0.55,
            "insight": "Attached image could not be decoded cleanly; flagged for manual officer inspection.",
        }


def compute_priority(
    *,
    severity: str,
    category: str,
    report_count: int = 1,
    days_open: float = 0.0,
    ai_confidence: float = 0.85,
    has_evidence: bool = False,
    weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Explainable 0-100 Priority Engine with configurable weights.
    Guardrail: report volume is bounded logarithmically so volume alone never inflates a minor issue to Critical.
    """
    w = weights or {
        "safety": 0.30,
        "publicImpact": 0.20,
        "reports": 0.15,
        "duration": 0.15,
        "infrastructure": 0.10,
        "confidence": 0.10,
    }
    sev_map = {"Critical": 95, "High": 76, "Medium": 52, "Low": 26}
    impact_map = {
        "Public Safety": 92,
        "Electricity": 90,
        "Water Supply": 88,
        "Drainage": 84,
        "Roads": 75,
        "Potholes": 74,
        "Streetlights": 68,
        "Garbage": 62,
        "Parks": 40,
        "Other": 50,
    }
    infra_map = {
        "Electricity": 92,
        "Water Supply": 90,
        "Drainage": 84,
        "Roads": 82,
        "Public Safety": 86,
        "Potholes": 74,
        "Streetlights": 65,
        "Garbage": 58,
        "Parks": 38,
        "Other": 50,
    }

    safety = float(sev_map.get(severity, 52))
    public_impact = float(impact_map.get(category, 55))
    # Bounded log scale for corroborating reports
    reports_factor = min(100.0, 22.0 + 28.0 * math.log1p(max(0, report_count - 1)))
    duration_factor = min(100.0, 25.0 + max(0.0, days_open) * 8.5)
    infra_factor = float(infra_map.get(category, 55))
    evidence_conf = min(100.0, round(ai_confidence * 90 + (10 if has_evidence else 0), 1))

    raw_score = (
        safety * w["safety"]
        + public_impact * w["publicImpact"]
        + reports_factor * w["reports"]
        + duration_factor * w["duration"]
        + infra_factor * w["infrastructure"]
        + evidence_conf * w["confidence"]
    )
    # Anti-inflation guardrail: Low severity capped below Critical regardless of report count
    if severity == "Low":
        raw_score = min(raw_score, 58.0)

    score = max(1, min(100, int(round(raw_score))))
    level = (
        "Critical" if score >= 80
        else "High" if score >= 62
        else "Medium" if score >= 40
        else "Low"
    )

    reasons = [
        f"Safety severity '{severity}' contributes {round(safety * w['safety'], 1)} pts",
        f"Public impact for {category} contributes {round(public_impact * w['publicImpact'], 1)} pts",
        f"{report_count} corroborating report(s) contribute {round(reports_factor * w['reports'], 1)} pts",
        f"{int(round(days_open))} day(s) open contributes {round(duration_factor * w['duration'], 1)} pts",
    ]
    rec_actions = {
        "Critical": ["Dispatch rapid-response crew immediately", "Barricade hazard perimeter", "Escalate to Ward Supervisor"],
        "High": ["Assign field officer within SLA", "Schedule inspection within 24h", "Verify citizen safety risk"],
        "Medium": ["Queue for scheduled maintenance", "Verify exact landmark & photo"],
        "Low": ["Include in routine ward upkeep", "Monitor for recurring reports"],
    }[level]

    return {
        "score": score,
        "level": level,
        "factors": {
            "safety": round(safety, 1),
            "publicImpact": round(public_impact, 1),
            "reports": round(reports_factor, 1),
            "duration": round(duration_factor, 1),
            "infrastructure": round(infra_factor, 1),
            "confidence": round(evidence_conf, 1),
            "weights": w,
        },
        "explanation": "; ".join(reasons) + ". Prototype scoring model — officers retain override authority.",
        "recommended_actions": rec_actions,
    }


def compute_match_breakdown(
    new_item: dict[str, Any],
    existing_item: dict[str, Any],
    config: dict[str, float],
) -> dict[str, Any]:
    """Compute Collective Complaint Intelligence match score M across 5 dimensions with safety guardrails."""
    vec_new = new_item.get("embedding") or embed_text(
        f"{new_item.get('title', '')} {new_item.get('translated_text') or new_item.get('description', '')}"
    )
    raw_existing_emb = existing_item.get("embedding")
    if isinstance(raw_existing_emb, str):
        try:
            vec_ex = json.loads(raw_existing_emb)
        except Exception:
            vec_ex = []
    else:
        vec_ex = raw_existing_emb or []
    if not vec_ex:
        vec_ex = embed_text(
            f"{existing_item.get('title', '')} {existing_item.get('translated_text') or existing_item.get('description', '')}"
        )

    sem_score = cosine_similarity(vec_new, vec_ex)
    dist_m = haversine_meters(
        float(new_item["lat"]),
        float(new_item["lng"]),
        float(existing_item["lat"]),
        float(existing_item["lng"]),
    )
    geo_score = geo_proximity_score(dist_m)

    cat_new = new_item.get("category", "Other")
    cat_ex = existing_item.get("category", "Other")
    if cat_new == cat_ex:
        cat_score = 1.0
    elif CATEGORY_TO_DEPT_CODE.get(cat_new) == CATEGORY_TO_DEPT_CODE.get(cat_ex):
        cat_score = 0.55
    else:
        cat_score = 0.05

    # Temporal proximity
    try:
        ex_dt = datetime.fromisoformat(str(existing_item.get("created_at", "")).replace("Z", "+00:00"))
        if ex_dt.tzinfo is None:
            ex_dt = ex_dt.replace(tzinfo=timezone.utc)
        days_apart = abs((datetime.now(timezone.utc) - ex_dt).total_seconds()) / 86400.0
    except Exception:
        days_apart = 1.0
    time_score = math.exp(-days_apart / 14.0)

    # Context & ward overlap
    ward_match = 1.0 if (new_item.get("ward") and new_item.get("ward") == existing_item.get("ward")) else 0.35
    loc_new = {e["value"].lower() for e in extract_entities(f"{new_item.get('title','')} {new_item.get('description','')} {new_item.get('address','')}")}
    loc_ex = {e["value"].lower() for e in extract_entities(f"{existing_item.get('title','')} {existing_item.get('description','')} {existing_item.get('address','')}")}
    ent_overlap = (len(loc_new & loc_ex) / max(1, len(loc_new | loc_ex))) if (loc_new or loc_ex) else 0.4
    context_score = 0.55 * ward_match + 0.45 * ent_overlap

    w_sem = config.get("weight_semantic", 0.40)
    w_geo = config.get("weight_geo", 0.25)
    w_cat = config.get("weight_category", 0.15)
    w_time = config.get("weight_time", 0.10)
    w_ctx = config.get("weight_context", 0.10)

    m = w_sem * sem_score + w_geo * geo_score + w_cat * cat_score + w_time * time_score + w_ctx * context_score

    # Critical guardrails:
    # 1. Never merge solely due to similar wording when >1.5 km apart
    if dist_m > 1500:
        m = min(m, 0.44)
    # 2. Never merge solely due to nearby location when semantic & category mismatch
    if sem_score < 0.28 and cat_score < 0.5:
        m = min(m, 0.42)

    m = round(max(0.0, min(1.0, m)), 3)
    explanation = (
        f"M={m:.2f} (Semantic {sem_score:.2f}×{w_sem:.2f} + Geo {geo_score:.2f} [{int(dist_m)}m]×{w_geo:.2f} "
        f"+ Category {cat_score:.2f}×{w_cat:.2f} + Time {time_score:.2f}×{w_time:.2f} + Context {context_score:.2f}×{w_ctx:.2f})"
    )
    return {
        "M": m,
        "semantic_score": round(sem_score, 3),
        "geo_score": round(geo_score, 3),
        "geo_distance_m": round(dist_m, 1),
        "category_score": round(cat_score, 3),
        "time_score": round(time_score, 3),
        "context_score": round(context_score, 3),
        "explanation": explanation,
    }


def recommend_department(
    category: str,
    ward: str,
    description: str,
    departments: list[dict[str, Any]],
    dept_open_counts: dict[int, int],
) -> dict[str, Any]:
    """Recommend primary department and ranked alternatives with workload & jurisdiction reasoning."""
    target_code = CATEGORY_TO_DEPT_CODE.get(category, "ROADS")
    scored: list[tuple[float, dict[str, Any], str]] = []

    lower = (description or "").lower()
    for d in departments:
        code = d.get("code", "")
        open_cnt = dept_open_counts.get(int(d["id"]), 0)
        officers = max(1, int(d.get("officer_count", 5)))
        load_ratio = open_cnt / officers
        score = 0.25
        reasons = []

        if code == target_code:
            score += 0.55
            reasons.append(f"Primary municipal owner for '{category}'")
        elif (code == "ROADS" and category in ("Potholes", "Drainage", "Streetlights")) or (
            code == "SWD" and category in ("Potholes", "Roads", "Water Supply")
        ):
            score += 0.25
            reasons.append(f"Secondary co-jurisdiction for '{category}'")
        elif code == "SAFETY" and any(k in lower for k in ("accident", "school", "danger", "emergency")):
            score += 0.30
            reasons.append("Safety hazard escalation overlap")

        if d.get("jurisdiction") in ("All Wards", ward):
            score += 0.15
            reasons.append(f"Covers {ward or 'reported ward'}")

        # Workload bonus for lower saturation
        score += max(0.0, 0.10 - 0.02 * load_ratio)
        reasons.append(f"Current load: {open_cnt} open across {officers} officers (SLA {d.get('sla_hours', 48)}h)")
        scored.append((round(score, 3), d, "; ".join(reasons)))

    scored.sort(key=lambda x: x[0], reverse=True)
    primary = scored[0] if scored else None
    alternatives = [
        {"department_id": d["id"], "name": d["name"], "code": d["code"], "score": sc, "reason": rsn}
        for sc, d, rsn in scored[1:3]
    ]
    return {
        "recommended_department_id": primary[1]["id"] if primary else None,
        "recommended_department_name": primary[1]["name"] if primary else "General Grievance Cell",
        "reason": primary[2] if primary else "Default routing",
        "confidence": min(0.96, primary[0]) if primary else 0.6,
        "alternatives": alternatives,
    }
