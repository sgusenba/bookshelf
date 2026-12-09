"""Review queue for photo detections."""

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import ScanCandidate, ScanDetection
from app.recognition import gemini, local_vlm, pipeline
from app.routes.books import render_form
from app.services import books as booksvc
from app.services import jobs
from app.services.genre_map import suggest_genre_ids
from app.web import flash, redirect, render, require_login, tr

router = APIRouter(dependencies=[Depends(require_login)])
TABS = ["open", "needs_review", "matched", "no_match", "accepted", "rejected"]


def _detection(db: Session, det_id: int) -> ScanDetection:
    det = db.get(ScanDetection, det_id)
    if det is None:
        raise HTTPException(404)
    return det


def _candidate(det: ScanDetection, cand_id: int) -> ScanCandidate:
    cand = next((c for c in det.candidates if c.id == cand_id), None)
    if cand is None:
        raise HTTPException(404)
    return cand


def _pending(db: Session, kind: str) -> set[int]:
    from sqlalchemy import select

    from app.models import Job

    rows = db.scalars(select(Job.payload).where(Job.kind == kind, Job.status.in_(["queued", "running"])))
    return {p.get("detection_id") for p in rows}


@router.get("/review")
def review(request: Request, status: str = "open", db: Session = Depends(get_db)):
    status = status if status in TABS else "open"
    return render(
        request, "review.html", db=db, detections=pipeline.open_detections(db, status), tab=status,
        tabs=TABS, gemini_on=gemini.enabled(db), gemini_configured=gemini.configured(db),
        local_ready=local_vlm.installed(db), pending_local=_pending(db, "local_detection"),
        pending_gemini=_pending(db, "gemini_detection"),
    )


@router.get("/review/{det_id}/use/{cand_id}")
def use_candidate(request: Request, det_id: int, cand_id: int, db: Session = Depends(get_db)):
    det = _detection(db, det_id)
    meta = pipeline.full_meta(db, _candidate(det, cand_id))
    genre_ids = suggest_genre_ids(db, meta.subjects)
    data = booksvc.BookInput.from_meta(meta, genre_ids)
    dups = booksvc.find_duplicates(db, data.isbn, data.title, data.authors)
    note = tr(request)("(suggested from the book's subjects; please check)") if genre_ids else None
    return render_form(request, db, data, duplicates=dups, detection_id=det.id,
                       source=meta.source.replace("+", ", "), suggested_note=note)


@router.get("/review/{det_id}/manual")
def manual_entry(request: Request, det_id: int, db: Session = Depends(get_db)):
    det = _detection(db, det_id)
    guess = (det.gemini_result or {}).get("title") or det.query or ""
    return render_form(request, db, booksvc.BookInput(title=guess), detection_id=det.id)


@router.post("/review/{det_id}/accept/{cand_id}")
def quick_accept(request: Request, det_id: int, cand_id: int, db: Session = Depends(get_db)):
    det = _detection(db, det_id)
    cand = _candidate(det, cand_id)
    dups = booksvc.find_duplicates(db, cand.isbn, cand.title, (cand.authors or "").split(", "))
    if dups:
        return redirect(f"/review/{det.id}/use/{cand.id}")  # let the user decide on the form
    book = pipeline.accept_candidate(db, det, cand)
    flash(request, tr(request)("Saved “{title}”.", title=book.title), "success")
    return redirect(f"/review?status={request.query_params.get('tab', 'open')}#det-{det.id}")


@router.post("/review/accept-matched")
def accept_all_matched(request: Request, db: Session = Depends(get_db)):
    count = skipped = 0
    for det in pipeline.open_detections(db, "matched", limit=500):
        cand = det.candidates[0] if det.candidates else None
        if cand is None:
            continue
        if booksvc.find_duplicates(db, cand.isbn, cand.title, (cand.authors or "").split(", ")):
            skipped += 1
            continue
        pipeline.accept_candidate(db, det, cand)
        count += 1
    _ = tr(request)
    flash(request, _("Added {n} books.", n=count) + (" " + _("{n} possible duplicates left for review.", n=skipped)
                                                    if skipped else ""), "success")
    return redirect("/review")


@router.post("/review/{det_id}/reject")
def reject(request: Request, det_id: int, db: Session = Depends(get_db)):
    det = _detection(db, det_id)
    det.status = "rejected"
    db.commit()
    return redirect(f"/review#det-{det.id}")


@router.post("/review/{det_id}/reopen")
def reopen(request: Request, det_id: int, db: Session = Depends(get_db)):
    det = _detection(db, det_id)
    det.status = "needs_review" if det.candidates else "no_match"
    det.book_id = None
    db.commit()
    return redirect(f"/review#det-{det.id}")


@router.post("/review/{det_id}/search")
def search_again(request: Request, det_id: int, q: str = Form(""), db: Session = Depends(get_db)):
    det = _detection(db, det_id)
    try:
        pipeline.search_and_score(det, q.strip(), q.strip())
        if det.status == "matched":  # a manual search is a strong hint but still needs a tap
            det.status = "needs_review" if det.confidence < 0.99 else "matched"
        db.commit()
    except pipeline.SourcesUnreachable:
        db.rollback()
        flash(request, tr(request)("The book sources could not be reached. Please try again later."), "error")
    return redirect(f"/review#det-{det.id}")


@router.post("/review/{det_id}/gemini")
def ask_gemini(request: Request, det_id: int, db: Session = Depends(get_db)):
    det = _detection(db, det_id)
    _ = tr(request)
    if not gemini.configured(db):
        flash(request, _("Gemini is not configured (no API key)."), "error")
    elif jobs.pending_exists(db, "gemini_detection", "detection_id", det.id):
        flash(request, _("Already queued for Gemini."), "info")
    else:
        jobs.enqueue(db, "gemini_detection", {"detection_id": det.id, "manual": True}, max_attempts=3)
        flash(request, _("Queued for Gemini. Reload this page in a few seconds."), "success")
    return redirect(f"/review#det-{det.id}")


@router.post("/review/{det_id}/separate")
def separate(request: Request, det_id: int, db: Session = Depends(get_db)):
    """Undo a merge: the photo becomes its own detection again."""
    det = _detection(db, det_id)
    primary_id = det.merged_into_id
    if det.status == "merged":
        pipeline.separate(det)
        db.commit()
        flash(request, tr(request)("The photo is a separate detection again."), "success")
    return redirect(f"/review#det-{primary_id or det.id}")


@router.post("/review/{det_id}/local")
def ask_local(request: Request, det_id: int, db: Session = Depends(get_db)):
    det = _detection(db, det_id)
    _ = tr(request)
    if not local_vlm.installed(db):
        flash(request, _("The local model is not installed or not running."), "error")
    elif jobs.pending_exists(db, "local_detection", "detection_id", det.id):
        flash(request, _("Already queued for the local model."), "info")
    else:
        jobs.enqueue(db, "local_detection", {"detection_id": det.id, "manual": True}, max_attempts=3)
        flash(request, _("Queued for the local model. It runs on this server's CPU and can take a few minutes."),
              "success")
    return redirect(f"/review#det-{det.id}")
