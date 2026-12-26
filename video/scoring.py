from typing import List, Dict, Any
from config import HOOK_KEYWORDS

def score_segment(seg: dict, video_duration: float) -> float:
    text = seg.get("text", "")
    duration = seg["end"] - seg["start"]
    confidence = seg.get("confidence", 0.5)

    score = 0.0

    score += confidence * 20

    wps = len(text.split()) / max(duration, 1)
    score += min(wps / 2.5, 1.0) * 20

    keyword_hits = sum(
        1 for w in HOOK_KEYWORDS
        if w in text.lower()
    )

    score += min(keyword_hits * 5, 25)

    pos = seg["start"] / max(video_duration, 1)

    score += (
        10 if pos < 0.1 else
        5 if pos < 0.7 else
        3
    )

    score += (
        15 if 20 <= duration <= 40 else
        8 if 10 <= duration <= 45 else
        2
    )

    score += (
        10 if text and text[-1] in ".!?" else
        3 if text and text[-1] in ",;" else
        0
    )

    return round(min(score, 100), 2)