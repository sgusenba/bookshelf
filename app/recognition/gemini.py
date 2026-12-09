"""Optional Gemini (free tier) fallback for photos Tesseract could not match confidently."""

from __future__ import annotations

import logging
import threading
import time
from datetime import UTC, date, datetime, timedelta

from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import GeminiUsage
from app.services import app_settings

log = logging.getLogger(__name__)

PROMPT = (
    "The image shows the spine, front cover or back cover of one book. Read the printed text and "
    "identify the book. Return the title, subtitle, authors (as printed, 'First Last'), publisher, "
    "ISBN if one is visible, and the language (ISO 639-1 code) of the book. Use null for anything "
    "you cannot read or infer with reasonable certainty. confidence is your certainty from 0 to 1 "
    "that title and authors are correct."
)


class GeminiBook(BaseModel):
    title: str | None = None
    subtitle: str | None = None
    authors: list[str] = Field(default_factory=list)
    publisher: str | None = None
    isbn: str | None = None
    language: str | None = None
    confidence: float = 0.0


class QuotaExhausted(Exception):  # noqa: N818
    def __init__(self, retry_at: datetime, reason: str):
        super().__init__(reason)
        self.retry_at = retry_at


_lock = threading.Lock()
_last_call = 0.0


def next_reset() -> datetime:
    """Free-tier daily quotas reset at midnight Pacific time; 09:05 UTC is safely after that."""
    now = datetime.now(UTC)
    reset = now.replace(hour=9, minute=5, second=0, microsecond=0)
    return reset if reset > now else reset + timedelta(days=1)


# Key, model and budget can be set on the Settings page; the env file provides the defaults.
MIN_BUDGET, MAX_BUDGET = 1, 1500


def api_key(db: Session) -> str | None:
    return app_settings.get(db, "gemini_api_key") or get_settings().gemini_api_key or None


def key_source(db: Session) -> str | None:
    """"app" when the key was entered on the Settings page, "env" when it comes from the env file."""
    if app_settings.get(db, "gemini_api_key"):
        return "app"
    return "env" if get_settings().gemini_api_key else None


def model(db: Session) -> str:
    return app_settings.get(db, "gemini_model") or get_settings().gemini_model


def daily_budget(db: Session) -> int:
    value = app_settings.get(db, "gemini_daily_budget")
    return int(value) if value else get_settings().gemini_daily_budget


def configured(db: Session) -> bool:
    return bool(api_key(db))


def enabled(db: Session) -> bool:
    return configured(db) and bool(app_settings.get(db, "gemini_enabled"))


class InvalidKey(Exception):  # noqa: N818
    pass


def check_key(key: str, model_name: str) -> None:
    """Ask Google whether the key works for this model (costs no request from the daily budget).

    Raises InvalidKey when Google rejects key or model; network problems raise OSError-like errors.
    """
    from google import genai
    from google.genai import errors, types

    client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=10_000))
    try:
        client.models.get(model=model_name)
    except errors.ClientError as exc:
        if getattr(exc, "code", None) == 429:
            return  # the key works, it is only rate-limited right now
        raise InvalidKey(str(exc)[:200]) from exc


def usage_today(db: Session) -> int:
    row = db.get(GeminiUsage, datetime.now(UTC).date())
    return row.count if row else 0


def _reserve(db: Session) -> bool:
    """Atomically count one request against today's budget; False when the budget is used up."""
    budget = daily_budget(db)
    row = db.execute(
        text(
            "INSERT INTO gemini_usage (day, count) VALUES (:day, 1) "
            "ON CONFLICT (day) DO UPDATE SET count = gemini_usage.count + 1 "
            "WHERE gemini_usage.count < :budget RETURNING count"
        ),
        {"day": datetime.now(UTC).date(), "budget": budget},
    ).first()
    db.commit()
    return row is not None


def _throttle() -> None:
    global _last_call
    spacing = 60.0 / max(1, get_settings().gemini_rpm)
    with _lock:
        wait = _last_call + spacing - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_call = time.monotonic()


def recognize(db: Session, image_bytes: bytes) -> GeminiBook:
    key = api_key(db)
    if not key:
        raise RuntimeError("Gemini API key not configured")
    if not _reserve(db):
        raise QuotaExhausted(next_reset(), "daily Gemini budget used up")
    _throttle()

    from google import genai
    from google.genai import errors, types

    client = genai.Client(api_key=key)
    try:
        response = client.models.generate_content(
            model=model(db),
            contents=[types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg"), PROMPT],
            config=types.GenerateContentConfig(
                response_mime_type="application/json", response_schema=GeminiBook, temperature=0,
            ),
        )
    except errors.ClientError as exc:
        if getattr(exc, "code", None) == 429:
            message = str(exc)
            per_day = "PerDay" in message or "per day" in message.lower()
            retry = next_reset() if per_day else datetime.now(UTC) + timedelta(minutes=5)
            raise QuotaExhausted(retry, f"Gemini rate limit: {message[:200]}") from exc
        raise
    parsed = response.parsed
    if isinstance(parsed, GeminiBook):
        return parsed
    return GeminiBook.model_validate_json(response.text or "{}")


def usage_history(db: Session, days: int = 7) -> list[GeminiUsage]:
    since = date.today() - timedelta(days=days)
    return list(db.scalars(select(GeminiUsage).where(GeminiUsage.day >= since).order_by(GeminiUsage.day)))
