"""Split a shelf photo into individual book spines.

Spine boundaries are long, straight edges that run across most of the image. For each
column we measure the share of rows with a strong horizontal gradient; letters produce
short edges and score low, while the gaps between books score high. Peaks in that
profile are the boundaries. The same is done on rows for books stacked flat.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class Region:
    x0: int
    y0: int
    x1: int
    y1: int
    vertical: bool  # True: upright spine (text usually rotated 90°)

    @property
    def width(self) -> int:
        return self.x1 - self.x0

    @property
    def height(self) -> int:
        return self.y1 - self.y0


def _profile(gray: np.ndarray, axis: int) -> np.ndarray:
    """Share of pixels with strong edges perpendicular to `axis` (0: per column, 1: per row)."""
    if axis == 0:
        grad = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
    else:
        grad = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))
    threshold = max(30.0, float(np.percentile(grad, 90)))
    strong = (grad > threshold).astype(np.float32)
    # Average along the edge direction, then keep only places where most of that window
    # is edge: long boundaries survive, short letter strokes do not.
    length = max(3, (gray.shape[0] if axis == 0 else gray.shape[1]) // 6)
    ksize = (1, length) if axis == 0 else (length, 1)  # cv2 ksize is (width, height)
    long_edges = (cv2.blur(strong, ksize) > 0.5).astype(np.float32)
    profile = long_edges.mean(axis=axis)
    return np.convolve(profile, np.ones(5) / 5, mode="same")


def _peaks(profile: np.ndarray, min_gap: int) -> list[int]:
    if profile.size == 0:
        return []
    # A boundary must be a long edge over at least a quarter of the image.
    threshold = max(0.25, float(profile.mean() + 1.0 * profile.std()))
    candidates = [
        i for i in range(1, len(profile) - 1)
        if profile[i] >= threshold and profile[i] >= profile[i - 1] and profile[i] >= profile[i + 1]
    ]
    peaks: list[int] = []
    for i in sorted(candidates, key=lambda j: -profile[j]):
        if all(abs(i - p) >= min_gap for p in peaks):
            peaks.append(i)
    return sorted(peaks)


def _cuts(peaks: list[int], size: int, min_size: int) -> list[tuple[int, int]]:
    bounds = [0, *peaks, size]
    pieces = []
    for a, b in zip(bounds, bounds[1:], strict=False):
        if b - a >= min_size:
            pieces.append((a, b))
    return pieces


def split_spines(bgr: np.ndarray, max_books: int = 60) -> list[Region]:
    h, w = bgr.shape[:2]
    scale = min(1.0, 1000 / max(h, w))
    small = cv2.resize(bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else bgr
    gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    sh, sw = gray.shape

    col_peaks = _peaks(_profile(gray, 0), max(8, int(sw * 0.02)))
    row_peaks = _peaks(_profile(gray, 1), max(8, int(sh * 0.02)))
    vertical = len(col_peaks) >= len(row_peaks)

    if vertical:
        pieces = _cuts(col_peaks, sw, max(12, int(sw * 0.02)))
        regions = [Region(int(a / scale), 0, int(b / scale), h, True) for a, b in pieces]
    else:
        pieces = _cuts(row_peaks, sh, max(12, int(sh * 0.02)))
        regions = [Region(0, int(a / scale), w, int(b / scale), False) for a, b in pieces]

    if len(regions) < 2 or len(regions) > max_books:
        return [Region(0, 0, w, h, h > w)]
    return regions


def crop(bgr: np.ndarray, region: Region, pad: int = 4) -> np.ndarray:
    h, w = bgr.shape[:2]
    return bgr[max(0, region.y0 - pad):min(h, region.y1 + pad), max(0, region.x0 - pad):min(w, region.x1 + pad)]
