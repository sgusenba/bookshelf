from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Book, User
from app.recognition import gemini, ocr
from app.services import app_settings
from app.services.auth import authenticate, hash_password
from app.web import flash, redirect, render, require_login, tr

router = APIRouter(dependencies=[Depends(require_login)])


@router.get("/settings")
def settings_page(request: Request, db: Session = Depends(get_db)):
    settings = get_settings()
    backups = sorted(settings.backups_dir.glob("*.dump"), reverse=True)[:5] if settings.backups_dir.exists() else []
    return render(
        request, "settings.html", db=db,
        gemini_configured=gemini.configured(db),
        gemini_key_source=gemini.key_source(db),
        gemini_key_hint=_key_hint(gemini.api_key(db)),
        gemini_enabled=bool(app_settings.get(db, "gemini_enabled")),
        gemini_used=gemini.usage_today(db),
        gemini_budget=gemini.daily_budget(db),
        gemini_model=gemini.model(db),
        gemini_budget_range=(gemini.MIN_BUDGET, gemini.MAX_BUDGET),
        auto_accept=bool(app_settings.get(db, "auto_accept_matches")),
        ocr_ok=ocr.available(),
        book_count=db.scalar(select(func.count(Book.id))) or 0,
        backups=[(b.name, b.stat().st_size) for b in backups],
        ca_available=(settings.data_dir / "caddy-root.crt").exists(),
        retention_days=settings.scan_retention_days,
    )


def _key_hint(key: str | None) -> str | None:
    """Never show the key itself, only its last characters."""
    return f"…{key[-4:]}" if key and len(key) > 8 else ("…" if key else None)


@router.post("/settings/recognition")
def save_recognition(request: Request, auto_accept: str = Form(""), db: Session = Depends(get_db)):
    app_settings.set_value(db, "auto_accept_matches", auto_accept == "1")
    flash(request, tr(request)("Settings saved."), "success")
    return redirect("/settings")


@router.post("/settings/gemini")
def save_gemini(
    request: Request,
    api_key: str = Form(""),
    remove_key: str = Form(""),
    model: str = Form(""),
    daily_budget: str = Form(""),
    gemini_enabled: str = Form(""),
    db: Session = Depends(get_db),
):
    _ = tr(request)
    api_key, model = api_key.strip(), model.strip() or get_settings().gemini_model
    try:
        budget = int(daily_budget)
    except ValueError:
        budget = gemini.daily_budget(db)
    if not gemini.MIN_BUDGET <= budget <= gemini.MAX_BUDGET:
        flash(request, _("The daily limit must be between {lo} and {hi}.", lo=gemini.MIN_BUDGET, hi=gemini.MAX_BUDGET),
              "error")
        return redirect("/settings#gemini")

    if remove_key == "1":
        app_settings.set_value(db, "gemini_api_key", None)
    key_to_check = api_key or (gemini.api_key(db) if model != gemini.model(db) else None)
    if key_to_check:
        try:
            gemini.check_key(key_to_check, model)
        except gemini.InvalidKey as exc:
            flash(request, _("Google rejected the key or the model: {error}", error=str(exc)), "error")
            return redirect("/settings#gemini")
        except Exception:  # noqa: BLE001 - offline: save anyway, the worker will report problems
            flash(request, _("Google could not be reached, so the key was saved without a check."), "info")
    if api_key:
        app_settings.set_value(db, "gemini_api_key", api_key)
    app_settings.set_value(db, "gemini_model", model if model != get_settings().gemini_model else None)
    app_settings.set_value(db, "gemini_daily_budget", budget if budget != get_settings().gemini_daily_budget else None)
    app_settings.set_value(db, "gemini_enabled", gemini_enabled == "1" and gemini.configured(db))
    flash(request, _("Settings saved."), "success")
    return redirect("/settings#gemini")


@router.post("/settings/password")
def change_password(
    request: Request,
    current: str = Form(...),
    new: str = Form(...),
    confirm: str = Form(...),
    uid: int = Depends(require_login),
    db: Session = Depends(get_db),
):
    _ = tr(request)
    user = db.get(User, uid)
    if user is None or authenticate(db, user.username, current) is None:
        flash(request, _("The current password is wrong."), "error")
    elif len(new) < 8:
        flash(request, _("The new password must have at least 8 characters."), "error")
    elif new != confirm:
        flash(request, _("The new passwords do not match."), "error")
    else:
        user.password_hash = hash_password(new)
        db.commit()
        flash(request, _("Password changed."), "success")
    return redirect("/settings")
