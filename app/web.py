"""Shared helpers for routes: templates, login requirement, flash messages."""

from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import __version__
from app.i18n import LANGUAGES, detect_language, translator
from app.models import FORMATS, ScanDetection

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
templates.env.globals["FORMATS"] = FORMATS
templates.env.globals["LANGUAGES"] = LANGUAGES
templates.env.globals["version"] = __version__


class LoginRequired(Exception):  # noqa: N818
    pass


def require_login(request: Request) -> int:
    uid = request.session.get("uid")
    if not uid:
        raise LoginRequired()
    return uid


def login_redirect(request: Request) -> RedirectResponse | HTMLResponse:
    target = f"/login?next={quote(request.url.path)}"
    if request.headers.get("HX-Request"):
        return HTMLResponse("", headers={"HX-Redirect": target})
    return RedirectResponse(target, status_code=303)


def flash(request: Request, message: str, kind: str = "info") -> None:
    request.session.setdefault("flash", []).append({"message": message, "kind": kind})


def tr(request: Request):
    return translator(detect_language(request))


def open_review_count(db: Session) -> int:
    return db.scalar(
        select(func.count(ScanDetection.id)).where(ScanDetection.status.in_(["matched", "needs_review", "no_match"]))
    ) or 0


def render(request: Request, name: str, db: Session | None = None, status_code: int = 200,
           **context: Any) -> HTMLResponse:
    lang = detect_language(request)
    ctx = {
        "request": request,
        "lang": lang,
        "_": translator(lang),
        "flashes": request.session.pop("flash", []) if "session" in request.scope else [],
        "review_count": open_review_count(db) if db is not None else 0,
        "path": request.url.path,
    }
    ctx.update(context)
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)
