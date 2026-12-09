"""Offline photo processing: barcode → segmentation → OCR → catalog search → scoring."""

from __future__ import annotations

import io
import logging

import cv2
import numpy as np
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Book, ScanCandidate, ScanDetection, ScanUpload
from app.recognition import barcode, gemini, ocr, segment
from app.recognition.scoring import classify, score_candidate
from app.services import app_settings, files, jobs, metadata
from app.services import books as booksvc
from app.services import isbn as isbnlib
from app.services.genre_map import suggest_genre_ids
from app.services.metadata import BookMeta

log = logging.getLogger(__name__)
OPEN_STATUSES = ("matched", "needs_review", "no_match")
MAX_CANDIDATES = 5


class SourcesUnreachable(Exception):  # noqa: N818
    pass


def _status(confidence: float) -> str:
    s = get_settings()
    return classify(confidence, s.match_threshold, s.review_threshold)


def _set_candidates(det: ScanDetection, scored: list[tuple[float, BookMeta]]) -> None:
    """Merge new candidates with existing ones (same book keeps the higher score)."""
    merged: dict[str, tuple[float, BookMeta]] = {}
    for cand in det.candidates:
        meta = BookMeta.from_dict(cand.payload or {"source": cand.source, "title": cand.title})
        merged[meta.identity()] = (cand.score, meta)
    for score, meta in scored:
        key = meta.identity()
        if key not in merged or merged[key][0] < score:
            merged[key] = (score, meta)
    best = sorted(merged.values(), key=lambda sm: -sm[0])[:MAX_CANDIDATES]
    det.candidates.clear()
    for score, meta in best:
        det.candidates.append(ScanCandidate(
            source=meta.source, isbn=meta.isbn13, title=meta.title[:500],
            authors=meta.author_text[:500] or None, publisher=(meta.publisher or "")[:300] or None,
            year=meta.year, cover_url=meta.cover_url, score=score, payload=meta.to_dict(),
        ))
    det.confidence = best[0][0] if best else 0.0
    det.status = _status(det.confidence)


def resolve_isbn(db: Session, det: ScanDetection, isbn: str) -> None:
    result = metadata.lookup_isbn(db, isbn)
    if result.offline:
        raise SourcesUnreachable("book sources unreachable")
    det.query = isbn
    if result.meta:
        _set_candidates(det, [(1.0, result.meta)])
    else:
        det.confidence, det.status = 0.0, "no_match"


def search_and_score(det: ScanDetection, query: str, text: str | None = None) -> None:
    det.query = query
    if not query.strip():
        _set_candidates(det, [])
        return
    found, errors = metadata.search(query)
    if not found and len(errors) == len(metadata.SOURCES):
        raise SourcesUnreachable("book sources unreachable")
    basis = text or query
    _set_candidates(det, [(score_candidate(basis, m), m) for m in found])


def _cover_boost(crop_bgr: np.ndarray, det: ScanDetection) -> None:
    """Front covers: compare the photo with candidate cover images (perceptual hash)."""
    import imagehash

    photo = Image.fromarray(cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB))
    photo_hash = imagehash.phash(photo)
    changed = False
    for cand in det.candidates[:3]:
        if not cand.cover_url or cand.score >= 0.99:
            continue
        img = files.fetch_image(cand.cover_url, timeout=5)
        if img is None:
            continue
        similarity = 1 - (photo_hash - imagehash.phash(img)) / 64
        if similarity >= 0.8:
            cand.score = min(0.99, cand.score + 0.1)
            changed = True
    if changed:
        det.candidates.sort(key=lambda c: -c.score)
        det.confidence = det.candidates[0].score
        det.status = _status(det.confidence)


def process_upload(db: Session, upload_id: int) -> None:
    upload = db.get(ScanUpload, upload_id)
    if upload is None:
        return
    upload.status, upload.error = "processing", None
    for det in list(upload.detections):  # retries start clean
        if det.crop_path != upload.image_path:
            files.delete_file(det.crop_path)
        db.delete(det)
    db.commit()

    pil = Image.open(files.abs_path(upload.image_path)).convert("RGB")
    bgr = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)

    isbns = barcode.find_isbns(pil)
    for isbn in isbns:
        det = ScanDetection(upload=upload, kind="barcode", crop_path=upload.image_path, ocr_text=isbn)
        db.add(det)
        resolve_isbn(db, det, isbn)
        db.flush()

    if not (upload.mode == "cover" and isbns):
        if upload.mode == "shelf":
            regions = segment.split_spines(bgr)
        else:
            h, w = bgr.shape[:2]
            regions = [segment.Region(0, 0, w, h, False)]
        for region in regions:
            crop_bgr = segment.crop(bgr, region)
            kind = "spine" if upload.mode == "shelf" else "cover"
            crop_rel = files.save_pil(Image.fromarray(cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB)), "scans/crops")
            det = ScanDetection(upload=upload, kind=kind, crop_path=crop_rel)
            db.add(det)
            if ocr.available():
                rotations = (1, 3) if region.vertical else (0, 2)
                psm = 11 if kind == "cover" else 6
                lines, _k = ocr.read_crop(crop_bgr, rotations=rotations, psm=psm)
                det.ocr_text = ocr.lines_text(lines)
                search_and_score(det, ocr.build_query(lines), det.ocr_text)
                if kind == "cover" and det.candidates and det.status != "matched":
                    _cover_boost(crop_bgr, det)
            else:
                det.status, det.ocr_text = "no_match", None
            db.flush()

    upload.status = "done"
    db.commit()
    after_detection(db, upload.detections)


def after_detection(db: Session, detections: list[ScanDetection]) -> None:
    """Auto-accept confident matches (if enabled) and queue Gemini for the unsure ones."""
    auto = app_settings.get(db, "auto_accept_matches")
    use_gemini = gemini.enabled(db)
    for det in detections:
        if det.status == "matched" and auto and det.candidates:
            accept_candidate(db, det, det.candidates[0])
        elif det.status in ("needs_review", "no_match") and use_gemini and det.crop_path and not det.gemini_used:
            if not jobs.pending_exists(db, "gemini_detection", "detection_id", det.id):
                jobs.enqueue(db, "gemini_detection", {"detection_id": det.id}, max_attempts=3)


def gemini_detection(db: Session, detection_id: int, manual: bool = False) -> None:
    det = db.get(ScanDetection, detection_id)
    if det is None or det.status in ("accepted", "rejected") or not det.crop_path:
        return
    if not gemini.configured() or (not manual and not gemini.enabled(db)):
        return
    with Image.open(files.abs_path(det.crop_path)) as img:
        img = img.convert("RGB")
        img.thumbnail((1024, 1024))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)  # re-encoded: no EXIF leaves the network
    result = gemini.recognize(db, buf.getvalue())
    det.gemini_used = True
    det.gemini_result = result.model_dump()

    scored: list[tuple[float, BookMeta]] = []
    text = " ".join(p for p in (result.title, result.subtitle, " ".join(result.authors)) if p)
    isbn13 = isbnlib.to_isbn13(result.isbn) if result.isbn else None
    if isbn13:
        lookup = metadata.lookup_isbn(db, isbn13)
        if lookup.meta:
            agree = score_candidate(text, lookup.meta) if text else 0.0
            scored.append((max(0.9, agree), lookup.meta))
    if result.title:
        query = f"{result.title} {result.authors[0] if result.authors else ''}".strip()
        found, _errors = metadata.search(query)
        scored += [(score_candidate(text, m), m) for m in found]
    if result.title and not scored:
        scored.append((round(0.6 * result.confidence, 3), BookMeta(
            source="gemini", title=result.title, subtitle=result.subtitle, authors=result.authors,
            publisher=result.publisher, language=result.language,
        )))
    if scored:
        _set_candidates(det, scored)
    db.commit()
    after_detection(db, [det])


def full_meta(db: Session, cand: ScanCandidate) -> BookMeta:
    meta = BookMeta.from_dict(cand.payload or {"source": cand.source, "title": cand.title})
    if meta.isbn13:
        result = metadata.lookup_isbn(db, meta.isbn13)
        if result.meta:
            return result.meta
    return meta


def accept_candidate(db: Session, det: ScanDetection, cand: ScanCandidate) -> Book:
    meta = full_meta(db, cand)
    data = booksvc.BookInput.from_meta(meta, suggest_genre_ids(db, meta.subjects))
    book = booksvc.create_book(db, data)
    det.status, det.book_id = "accepted", book.id
    db.commit()
    return book


def refresh_metadata(db: Session, book_id: int) -> None:
    """Fill in a book that was saved with only its ISBN while the sources were offline."""
    book = db.get(Book, book_id)
    if book is None or not book.metadata_pending or not book.isbn13:
        return
    result = metadata.lookup_isbn(db, book.isbn13, use_cache=False)
    if result.offline:
        raise SourcesUnreachable("book sources still unreachable")
    if result.meta:
        data = booksvc.BookInput.from_meta(result.meta, suggest_genre_ids(db, result.meta.subjects))
        data.copies, data.notes = book.copies, book.notes
        if book.genres:
            data.genre_ids = [g.id for g in book.genres]
        booksvc.apply_input(db, book, data)
    book.metadata_pending = False
    db.commit()


def open_detections(db: Session, status: str = "open", limit: int = 50) -> list[ScanDetection]:
    stmt = select(ScanDetection)
    if status == "open":
        stmt = stmt.where(ScanDetection.status.in_(OPEN_STATUSES))
    else:
        stmt = stmt.where(ScanDetection.status == status)
    order = {"needs_review": 0, "matched": 1, "no_match": 2}
    rows = list(db.scalars(stmt.order_by(ScanDetection.id.desc()).limit(limit)))
    return sorted(rows, key=lambda d: (order.get(d.status, 3), -d.id))
