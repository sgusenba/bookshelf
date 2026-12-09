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
        gemini_configured=gemini.configured(),
        gemini_enabled=bool(app_settings.get(db, "gemini_enabled")),
        gemini_used=gemini.usage_today(db),
        gemini_budget=settings.gemini_daily_budget,
        gemini_model=settings.gemini_model,
        auto_accept=bool(app_settings.get(db, "auto_accept_matches")),
        ocr_ok=ocr.available(),
        book_count=db.scalar(select(func.count(Book.id))) or 0,
        backups=[(b.name, b.stat().st_size) for b in backups],
        ca_available=(settings.data_dir / "caddy-root.crt").exists(),
        retention_days=settings.scan_retention_days,
    )


@router.post("/settings/recognition")
def save_recognition(
    request: Request,
    gemini_enabled: str = Form(""),
    auto_accept: str = Form(""),
    db: Session = Depends(get_db),
):
    app_settings.set_value(db, "gemini_enabled", gemini_enabled == "1")
    app_settings.set_value(db, "auto_accept_matches", auto_accept == "1")
    flash(request, tr(request)("Settings saved."), "success")
    return redirect("/settings")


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
