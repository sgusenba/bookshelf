from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.middleware.sessions import SessionMiddleware

from app.config import get_settings
from app.db import get_engine
from app.routes import admin, auth, books, io, media, photos, review, scan, settings_page
from app.web import LoginRequired, login_redirect

BASE = Path(__file__).parent


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(title="Bookshelf", docs_url=None, redoc_url=None, openapi_url=None)
    application.add_middleware(
        SessionMiddleware,
        secret_key=settings.secret_key,
        session_cookie="bookshelf_session",
        max_age=60 * 60 * 24 * 30,
        same_site="lax",
        https_only=settings.secure_cookies,
    )
    application.mount("/static", StaticFiles(directory=BASE / "static"), name="static")

    @application.exception_handler(LoginRequired)
    async def _login_required(request: Request, exc: LoginRequired):
        return login_redirect(request)

    @application.get("/health", response_class=PlainTextResponse)
    def health() -> str:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return "ok"

    @application.get("/ca.crt")
    def ca_certificate() -> Response:
        """Local TLS root certificate (copied by install.sh) so phones can trust the site."""
        path = settings.data_dir / "caddy-root.crt"
        if not path.exists():
            return PlainTextResponse("not available", status_code=404)
        return FileResponse(path, media_type="application/x-x509-ca-cert", filename="bookshelf-ca.crt")

    @application.get("/manifest.webmanifest")
    def manifest() -> FileResponse:
        return FileResponse(BASE / "static" / "manifest.webmanifest", media_type="application/manifest+json")

    for module in (auth, books, scan, photos, review, admin, settings_page, io, media):
        application.include_router(module.router)
    return application


app = create_app()
