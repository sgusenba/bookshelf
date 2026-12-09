"""Optional local vision model (served by Ollama on this machine) for photos Tesseract could not match.

Nothing leaves the network. It runs on the CPU, so a photo takes from several seconds to a few minutes;
jobs run in their own worker (``bookshelf-worker --queue vision``) so normal uploads do not wait.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.recognition.gemini import PROMPT, GeminiBook
from app.services import app_settings

log = logging.getLogger(__name__)


class LocalUnavailable(Exception):  # noqa: N818
    """Ollama is not running or the model is missing; the job is retried later."""


@dataclass
class Status:
    reachable: bool = False
    version: str | None = None
    models: dict[str, int] = field(default_factory=dict)  # name -> size in bytes
    pulling: bool = False


_cache: tuple[float, Status] | None = None


def status(force: bool = False) -> Status:
    """What Ollama reports (cached for 30 s: the review page asks often)."""
    global _cache
    if not force and _cache and time.monotonic() - _cache[0] < 30:
        return _cache[1]
    st = Status()
    base = get_settings().local_ai_url
    try:
        with httpx.Client(timeout=2) as client:
            st.version = client.get(f"{base}/api/version").json().get("version")
            st.models = {m["name"]: m.get("size", 0) for m in client.get(f"{base}/api/tags").json().get("models", [])}
            st.reachable = True
    except (httpx.HTTPError, ValueError):
        pass
    _cache = (time.monotonic(), st)
    return st


def model(db: Session) -> str:
    return app_settings.get(db, "local_model") or get_settings().local_ai_model


def _normalize(name: str) -> str:
    return name if ":" in name else f"{name}:latest"


def installed(db: Session, st: Status | None = None) -> bool:
    st = st or status()
    return st.reachable and _normalize(model(db)) in st.models


def enabled(db: Session) -> bool:
    return bool(app_settings.get(db, "local_enabled")) and installed(db)


def recognize(db: Session, image_bytes: bytes) -> GeminiBook:
    import base64

    settings = get_settings()
    body = {
        "model": model(db),
        "stream": False,
        "format": GeminiBook.model_json_schema(),
        "think": False,  # thinking models would write thousands of tokens first
        "options": {"temperature": 0, "num_predict": 400},
        "keep_alive": "10m",
        "messages": [{"role": "user", "content": PROMPT, "images": [base64.b64encode(image_bytes).decode()]}],
    }
    try:
        resp = httpx.post(f"{settings.local_ai_url}/api/chat", json=body, timeout=settings.local_ai_timeout)
    except httpx.TransportError as exc:
        raise LocalUnavailable(f"Ollama is not reachable: {exc}") from exc
    if resp.status_code == 404:
        raise LocalUnavailable(f"model {model(db)} is not installed")
    resp.raise_for_status()
    content = resp.json().get("message", {}).get("content") or "{}"
    return GeminiBook.model_validate_json(content)


def pull(name: str) -> None:
    """Download a model (several GB; can take a long time)."""
    resp = httpx.post(f"{get_settings().local_ai_url}/api/pull", json={"model": name, "stream": False},
                      timeout=httpx.Timeout(10, read=6 * 3600))
    resp.raise_for_status()
    if resp.json().get("status") != "success":
        raise RuntimeError(f"download of {name} failed: {resp.text[:200]}")
    status(force=True)
