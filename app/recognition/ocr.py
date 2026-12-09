"""Tesseract OCR helpers tuned for book spines and covers."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np

from app.config import get_settings

log = logging.getLogger(__name__)

STOPWORDS = {
    "roman", "novel", "verlag", "edition", "taschenbuch", "paperback", "band", "bestseller",
    "spiegel", "the", "der", "die", "das", "und", "and", "von", "by", "isbn", "auflage",
}


@dataclass
class OcrLine:
    text: str
    height: float
    conf: float


@lru_cache
def available() -> bool:
    try:
        import pytesseract

        pytesseract.get_tesseract_version()
        return True
    except Exception as exc:
        log.warning("Tesseract is not available: %s", exc)
        return False


def ocr_lines(gray: np.ndarray, psm: int = 11) -> list[OcrLine]:
    import pytesseract

    data = pytesseract.image_to_data(
        gray, lang=get_settings().tesseract_langs, config=f"--psm {psm}",
        output_type=pytesseract.Output.DICT,
    )
    groups: dict[tuple[int, int, int], list[int]] = {}
    for i, word in enumerate(data["text"]):
        if not word or not word.strip():
            continue
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            continue
        if conf < 35:
            continue
        groups.setdefault((data["block_num"][i], data["par_num"][i], data["line_num"][i]), []).append(i)
    lines = []
    for idx in groups.values():
        words = [data["text"][i].strip() for i in idx]
        heights = [data["height"][i] for i in idx]
        confs = [float(data["conf"][i]) for i in idx]
        lines.append(OcrLine(" ".join(words), float(np.median(heights)), float(np.mean(confs))))
    return lines


def quality(lines: list[OcrLine]) -> float:
    """Rough measure of how much plausible text was read."""
    total = 0.0
    for line in lines:
        letters = sum(ch.isalpha() for ch in line.text)
        total += letters * line.conf / 100
    return total


def _variants(gray: np.ndarray) -> list[np.ndarray]:
    out = [gray]
    if gray.mean() < 110:  # light text on a dark spine
        out.append(255 - gray)
    return out


def read_crop(bgr: np.ndarray, rotations: tuple[int, ...] = (0,), psm: int = 11) -> tuple[list[OcrLine], int]:
    """OCR a crop, trying several 90° rotations (k for np.rot90); returns the best lines and k."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    best: tuple[float, list[OcrLine], int] = (-1.0, [], 0)
    for k in rotations:
        rotated = np.ascontiguousarray(np.rot90(gray, k)) if k else gray
        h = rotated.shape[0]
        if h < 160:
            factor = min(3.0, 160 / max(h, 1))
            rotated = cv2.resize(rotated, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)
        for variant in _variants(rotated):
            try:
                lines = ocr_lines(variant, psm)
            except Exception as exc:
                log.warning("OCR failed: %s", exc)
                continue
            q = quality(lines)
            if q > best[0]:
                best = (q, lines, k)
    return best[1], best[2]


def build_query(lines: list[OcrLine], max_words: int = 8) -> str:
    """Pick the most useful words (biggest text first) for a catalog search."""
    words: list[str] = []
    seen: set[str] = set()
    for line in sorted(lines, key=lambda ln: -ln.height):
        for raw in line.text.split():
            word = re.sub(r"[^\w'’-]", "", raw).strip("-'’")
            if len(word) < 2 or word.isdigit():
                continue
            letters = sum(ch.isalpha() for ch in word)
            if letters / len(word) < 0.7 or word.lower() in STOPWORDS:
                continue
            if word.lower() in seen:
                continue
            seen.add(word.lower())
            words.append(word)
            if len(words) >= max_words:
                return " ".join(words)
    return " ".join(words)


def lines_text(lines: list[OcrLine]) -> str:
    return " | ".join(line.text for line in lines)
