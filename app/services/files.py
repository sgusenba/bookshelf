"""Storing images (covers, scan photos, crops) below the data directory."""

import io
import logging
import uuid
from datetime import datetime
from pathlib import Path

import httpx
from PIL import Image, ImageOps

from app.config import get_settings

log = logging.getLogger(__name__)

MAX_DOWNLOAD = 10 * 1024 * 1024


def abs_path(rel: str) -> Path:
    base = get_settings().data_dir.resolve()
    path = (base / rel).resolve()
    if base not in path.parents:
        raise ValueError("path outside data directory")
    return path


def open_image(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)
    return img.convert("RGB")


def save_pil(img: Image.Image, subdir: str, max_side: int | None = None, quality: int = 85) -> str:
    if max_side:
        img = img.copy()
        img.thumbnail((max_side, max_side))
    now = datetime.now()
    rel = f"{subdir}/{now:%Y}/{now:%m}/{uuid.uuid4().hex}.jpg"
    path = abs_path(rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(path, "JPEG", quality=quality, optimize=True)  # re-encoding drops EXIF
    return rel


def save_image(data: bytes, subdir: str, max_side: int | None = None) -> str:
    return save_pil(open_image(data), subdir, max_side)


def delete_file(rel: str | None) -> None:
    if not rel:
        return
    try:
        abs_path(rel).unlink(missing_ok=True)
    except (OSError, ValueError) as exc:
        log.warning("could not delete %s: %s", rel, exc)


def fetch_image(url: str, timeout: float | None = None) -> Image.Image | None:
    settings = get_settings()
    try:
        with httpx.Client(
            timeout=timeout or settings.http_timeout, follow_redirects=True,
            headers={"User-Agent": settings.user_agent},
        ) as client:
            resp = client.get(url)
        if resp.status_code != 200 or not resp.headers.get("content-type", "").startswith("image/"):
            return None
        if len(resp.content) > MAX_DOWNLOAD:
            return None
        img = open_image(resp.content)
        if img.width < 20 or img.height < 20:  # placeholder pixels
            return None
        return img
    except Exception as exc:  # network errors, broken images
        log.info("cover download failed for %s: %s", url, exc)
        return None


def download_cover(url: str | None) -> str | None:
    if not url:
        return None
    img = fetch_image(url)
    return save_pil(img, "covers", max_side=800) if img else None
