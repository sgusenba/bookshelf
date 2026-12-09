"""Uploading photos of spines/covers for offline recognition."""

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.datastructures import FormData, UploadFile

from app.config import get_settings
from app.db import get_db
from app.models import ScanUpload
from app.recognition import ocr, pipeline
from app.routes.common import form_data
from app.services import files, jobs
from app.web import flash, redirect, render, require_login, tr

router = APIRouter(dependencies=[Depends(require_login)])


def _uploads(db: Session) -> list[ScanUpload]:
    return list(db.scalars(select(ScanUpload).order_by(ScanUpload.id.desc()).limit(40)))


@router.get("/photos")
def photos(request: Request, db: Session = Depends(get_db)):
    uploads = _uploads(db)
    template = "photos/_list.html" if request.headers.get("HX-Request") else "photos/index.html"
    return render(request, template, db=db, uploads=uploads, ocr_ok=ocr.available(),
                  busy=any(u.status in ("queued", "processing") for u in uploads))


@router.post("/photos")
def upload_photos(request: Request, form: FormData = Depends(form_data), db: Session = Depends(get_db)):
    _ = tr(request)
    mode = form.get("mode") if form.get("mode") in ("cover", "shelf") else "cover"
    count = 0
    for item in form.getlist("photos"):
        if not isinstance(item, UploadFile) or not item.filename:
            continue
        data = item.file.read()
        try:
            rel = files.save_image(data, "scans/uploads", max_side=get_settings().max_image_side)
        except Exception:
            flash(request, _("Skipped {name}: not an image.", name=item.filename), "error")
            continue
        upload = ScanUpload(image_path=rel, mode=mode)
        db.add(upload)
        db.flush()
        jobs.enqueue(db, "process_upload", {"upload_id": upload.id}, commit=False)
        count += 1
    db.commit()
    if count:
        flash(request, _("{n} photos queued. Results appear in Review.", n=count), "success")
    return redirect("/photos")


@router.post("/photos/{upload_id}/retry")
def retry(request: Request, upload_id: int, db: Session = Depends(get_db)):
    upload = db.get(ScanUpload, upload_id)
    if not upload:
        raise HTTPException(404)
    upload.status, upload.error = "queued", None
    jobs.enqueue(db, "process_upload", {"upload_id": upload.id}, commit=False)
    db.commit()
    return redirect("/photos")


@router.post("/photos/{upload_id}/delete")
def delete_upload(request: Request, upload_id: int, db: Session = Depends(get_db)):
    upload = db.get(ScanUpload, upload_id)
    if not upload:
        raise HTTPException(404)
    for det in upload.detections:
        pipeline.release_merged(det)
        files.delete_file(det.crop_path)
    files.delete_file(upload.image_path)
    db.delete(upload)
    db.commit()
    flash(request, tr(request)("Photo deleted."), "success")
    return redirect("/photos")
