"""How well does a catalog candidate match the text read from a photo?"""

import re

from rapidfuzz import fuzz

from app.services.metadata import BookMeta
from app.services.text import normalize


def _title_score(title: str, text: str) -> float:
    if not title or not text:
        return 0.0
    if len(title) < 6:
        return 100.0 if re.search(rf"\b{re.escape(title)}\b", text) else float(fuzz.ratio(title, text))
    score = float(max(fuzz.partial_ratio(title, text), fuzz.token_set_ratio(title, text)))
    if len(text) < len(title):
        # A short OCR fragment can match part of a long title perfectly; scale by coverage.
        score *= len(text) / len(title)
    return score


def score_candidate(text: str, meta: BookMeta) -> float:
    """0..1; combines title similarity with author surname similarity."""
    t = normalize(text)
    title = normalize(meta.title)
    if not t or not title:
        return 0.0
    title_score = _title_score(title, t)
    if meta.subtitle:
        full = normalize(f"{meta.title} {meta.subtitle}")
        title_score = max(title_score, _title_score(full, t))

    surnames = [normalize(a).split(" ")[-1] for a in meta.authors if a]
    surnames = [s for s in surnames if len(s) >= 3]
    if surnames:
        author_score = max(float(fuzz.partial_ratio(s, t)) for s in surnames)
        combined = 0.65 * title_score + 0.35 * author_score
    else:
        combined = 0.85 * title_score
    return round(combined / 100, 3)


def classify(confidence: float, match_threshold: float, review_threshold: float) -> str:
    if confidence >= match_threshold:
        return "matched"
    if confidence >= review_threshold:
        return "needs_review"
    return "no_match"
