from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session
from starlette.datastructures import FormData

from app.db import get_db
from app.routes.common import form_data, uploaded_bytes
from app.services import exchange
from app.web import flash, redirect, require_login, tr

router = APIRouter(dependencies=[Depends(require_login)])


@router.get("/export.{fmt}")
def export(fmt: str, db: Session = Depends(get_db)) -> Response:
    stamp = date.today().isoformat()
    if fmt == "json":
        body, media = exchange.export_json(db), "application/json"
    else:
        body, media, fmt = exchange.export_csv(db), "text/csv", "csv"
    return Response(
        body, media_type=f"{media}; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="bookshelf-{stamp}.{fmt}"'},
    )


@router.post("/import")
def import_file(request: Request, form: FormData = Depends(form_data), db: Session = Depends(get_db)):
    _ = tr(request)
    content = uploaded_bytes(form, "file")
    if not content:
        flash(request, _("Please choose a CSV or JSON file."), "error")
        return redirect("/settings")
    try:
        rows = exchange.parse_upload(content, form["file"].filename or "")
        created, skipped = exchange.import_rows(db, rows, skip_existing_isbn=form.get("skip_existing") == "1")
    except Exception as exc:  # malformed files
        db.rollback()
        flash(request, _("Import failed: {e}", e=str(exc)[:200]), "error")
        return redirect("/settings")
    flash(request, _("Imported {n} books ({s} skipped).", n=created, s=skipped), "success")
    return redirect("/")
