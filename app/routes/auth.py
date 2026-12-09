from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy.orm import Session

from app.db import get_db
from app.i18n import LANGUAGES
from app.services.auth import authenticate
from app.web import redirect, render, tr

router = APIRouter()


def _safe_next(target: str | None) -> str:
    return target if target and target.startswith("/") and not target.startswith("//") else "/"


@router.get("/login")
def login_form(request: Request, next: str = "/"):
    return render(request, "login.html", next=_safe_next(next))


@router.post("/login")
def login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    next: str = Form("/"),
    db: Session = Depends(get_db),
):
    user = authenticate(db, username.strip(), password)
    if user is None:
        return render(
            request, "login.html", next=_safe_next(next), username=username,
            error=tr(request)("Wrong username or password."), status_code=401,
        )
    request.session.clear()
    request.session["uid"] = user.id
    return redirect(_safe_next(next))


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return redirect("/login")


@router.get("/lang/{code}")
def set_language(request: Request, code: str, next: str = "/"):
    response = redirect(_safe_next(next))
    if code in LANGUAGES:
        response.set_cookie("lang", code, max_age=60 * 60 * 24 * 365, samesite="lax")
    return response
