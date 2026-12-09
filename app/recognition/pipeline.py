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
from app.recognition import barcode, gemini, local_vlm, ocr, segment
from app.recognition.scoring import classify, score_candidate
from app.services import app_settings, files, jobs, metadata
from app.services import books as booksvc
from app.services import isbn as isbnlib
from app.services.genre_map import suggest_genre_ids
from app.services.metadata import BookMeta
from app.services.text import normalize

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
        release_merged(det)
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
            crop_pil = Image.fromarray(cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB))
            crop_rel = files.save_pil(crop_pil, "scans/crops")
            det = ScanDetection(upload=upload, kind=kind, crop_path=crop_rel, image_hash=crop_hash(crop_pil))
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

    # Photos of a book that was already photographed are folded into the earlier detection.
    results: list[ScanDetection] = []
    for det in list(upload.detections):
        earlier = find_duplicate(db, det)
        if earlier is None:
            results.append(det)
        else:
            merge_detections(db, earlier, det)
            if earlier not in results:
                results.append(earlier)
        db.flush()

    upload.status = "done"
    db.commit()
    after_detection(db, results)


# --- Duplicate photos -------------------------------------------------------------------------

HASH_MAX = 10  # of 64 hash bits may differ when the texts agree
HASH_MAX_NO_TEXT = 6  # stricter without text to confirm (or when the earlier one is already done)
TEXT_AGREE = 0.6
SAME_PHOTO = 0.95  # text this similar means the same photo again: no new evidence


def crop_hash(img: Image.Image) -> str:
    import imagehash

    return str(imagehash.phash(img))


def _hash_distance(a: str, b: str) -> int:
    import imagehash

    return imagehash.hex_to_hash(a) - imagehash.hex_to_hash(b)


def _text_similarity(a: str | None, b: str | None) -> float | None:
    from rapidfuzz import fuzz

    na, nb = normalize(a or ""), normalize(b or "")
    if len(na) < 4 or len(nb) < 4:
        return None
    return fuzz.token_set_ratio(na, nb) / 100


def _meta(cand: ScanCandidate) -> BookMeta:
    return BookMeta.from_dict(cand.payload or {"source": cand.source, "title": cand.title})


def _top_book(det: ScanDetection) -> str | None:
    """Identity of the best candidate, if it is at least a plausible match."""
    if not det.candidates or det.candidates[0].score < get_settings().review_threshold:
        return None
    return _meta(det.candidates[0]).identity()


def find_duplicate(db: Session, det: ScanDetection) -> ScanDetection | None:
    """An earlier detection (from another upload) showing the same book, if there is one.

    Same picture: similar perceptual hash of the crop, and the texts read from both do not contradict it.
    Same book: barcodes with the same ISBN, or open detections whose best candidate is the same book.
    """
    base = select(ScanDetection).where(
        ScanDetection.upload_id != det.upload_id,
        ScanDetection.id != det.id,
        ScanDetection.merged_into_id.is_(None),
        ScanDetection.status != "merged",
    )
    if det.kind == "barcode" and det.ocr_text:
        same_isbn = db.scalars(base.where(ScanDetection.kind == "barcode", ScanDetection.ocr_text == det.ocr_text)
                               .order_by(ScanDetection.id)).first()
        if same_isbn is not None:
            return same_isbn

    top = _top_book(det)
    if det.image_hash:
        rows = db.execute(
            select(ScanDetection.id, ScanDetection.image_hash)
            .where(base.whereclause, ScanDetection.kind == det.kind, ScanDetection.image_hash.is_not(None))
            .order_by(ScanDetection.id.desc()).limit(3000)
        ).all()
        close = sorted((_hash_distance(det.image_hash, h), i) for i, h in rows)
        for distance, other_id in close:
            if distance > HASH_MAX:
                break
            other = db.get(ScanDetection, other_id)
            sim = _text_similarity(det.ocr_text, other.ocr_text)
            same_book = top is not None and top == _top_book(other)
            if sim is not None and sim < TEXT_AGREE and not same_book:
                continue  # looks alike, reads differently: e.g. volumes of a series
            limit = HASH_MAX if (sim is not None or same_book) else HASH_MAX_NO_TEXT
            if other.status not in OPEN_STATUSES:
                limit = min(limit, HASH_MAX_NO_TEXT)
            if distance <= limit:
                return other

    if top is not None:  # e.g. the front cover and the back (barcode) of the same book
        for other in db.scalars(base.where(ScanDetection.status.in_(OPEN_STATUSES))
                                .order_by(ScanDetection.id).limit(500)):
            if _top_book(other) == top:
                return other
    return None


def merge_detections(db: Session, primary: ScanDetection, secondary: ScanDetection) -> None:
    """Fold `secondary` into `primary` and score the candidates again with the evidence of both."""
    secondary.status, secondary.merged_into_id = "merged", primary.id
    if primary.status not in OPEN_STATUSES:
        return  # already added or skipped: the new photo is just a repeat

    sim = _text_similarity(primary.ocr_text, secondary.ocr_text)
    independent = sim is None or sim < SAME_PHOTO
    lines: list[str] = []
    for text in (primary.ocr_text, secondary.ocr_text):
        for line in (text or "").split(" | "):
            if line.strip() and line not in lines:
                lines.append(line)
    text = " | ".join(lines) or None

    mine = {_meta(c).identity(): (c.score, _meta(c)) for c in primary.candidates}
    theirs = {_meta(c).identity(): (c.score, _meta(c)) for c in secondary.candidates}
    scored: list[tuple[float, BookMeta]] = []
    for key in mine.keys() | theirs.keys():
        a = mine[key][0] if key in mine else 0.0
        b = theirs[key][0] if key in theirs else 0.0
        meta = (mine.get(key) or theirs[key])[1]
        score = max(a, b, score_candidate(text, meta) if text else 0.0)
        if independent and key in mine and key in theirs:
            # Two different photos point to the same book: combine the evidence.
            score = max(score, min(0.98, 1 - (1 - a) * (1 - b)))
        scored.append((round(score, 3), meta))
    _set_candidates(primary, scored)
    primary.ocr_text = text
    if secondary.gemini_result and not primary.gemini_result:
        primary.gemini_result, primary.gemini_used = secondary.gemini_result, True
    if secondary.local_result and not primary.local_result:
        primary.local_result, primary.local_used = secondary.local_result, True

    words: list[str] = []
    for query in (primary.query, secondary.query):
        for word in (query or "").split():
            if word.lower() not in (w.lower() for w in words):
                words.append(word)
    query = " ".join(words[:10])
    if independent and primary.status != "matched" and query and query != primary.query:
        try:
            search_and_score(primary, query, text)
        except SourcesUnreachable:
            pass  # the combined candidates are still there


def release_merged(det: ScanDetection) -> None:
    """Give detections merged into `det` their own result back (before `det` is deleted)."""
    for child in list(det.merged):
        separate(child)


def separate(det: ScanDetection) -> None:
    det.merged_into_id = None
    det.status = _status(det.confidence) if det.candidates else "no_match"


def after_detection(db: Session, detections: list[ScanDetection]) -> None:
    """Auto-accept confident matches (if enabled); ask the vision fallbacks about the unsure ones.

    Order: the local model first (nothing leaves the network), then Gemini if it is still unsure.
    """
    auto = app_settings.get(db, "auto_accept_matches")
    use_local = local_vlm.enabled(db) if detections else False
    use_gemini = gemini.enabled(db) if detections else False
    for det in detections:
        if det.status == "matched" and auto and det.candidates:
            accept_candidate(db, det, det.candidates[0])
        elif det.status not in ("needs_review", "no_match") or not det.crop_path:
            continue
        elif use_local and not det.local_used:
            if not jobs.pending_exists(db, "local_detection", "detection_id", det.id):
                jobs.enqueue(db, "local_detection", {"detection_id": det.id}, max_attempts=3)
        elif use_gemini and not det.gemini_used:
            if not jobs.pending_exists(db, "gemini_detection", "detection_id", det.id):
                jobs.enqueue(db, "gemini_detection", {"detection_id": det.id}, max_attempts=3)


def _crop_jpeg(det: ScanDetection, max_side: int) -> bytes:
    with Image.open(files.abs_path(det.crop_path)) as img:
        img = img.convert("RGB")
        img.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)  # re-encoded: no EXIF leaves the process
    return buf.getvalue()


def _apply_vision(db: Session, det: ScanDetection, result: gemini.GeminiBook, source: str) -> None:
    """Turn what a vision model read into scored candidates (always via the catalog search)."""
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
            source=source, title=result.title, subtitle=result.subtitle, authors=result.authors,
            publisher=result.publisher, language=result.language,
        )))
    if scored:
        _set_candidates(det, scored)
    db.commit()
    after_detection(db, [det])


def gemini_detection(db: Session, detection_id: int, manual: bool = False) -> None:
    det = db.get(ScanDetection, detection_id)
    if det is None or det.status in ("accepted", "rejected", "merged") or not det.crop_path:
        return
    if not gemini.configured(db) or (not manual and not gemini.enabled(db)):
        return
    result = gemini.recognize(db, _crop_jpeg(det, 1024))
    det.gemini_used = True
    det.gemini_result = result.model_dump()
    _apply_vision(db, det, result, "gemini")


def local_detection(db: Session, detection_id: int, manual: bool = False) -> None:
    det = db.get(ScanDetection, detection_id)
    if det is None or det.status in ("accepted", "rejected", "merged") or not det.crop_path:
        return
    if not manual and not app_settings.get(db, "local_enabled"):
        return
    try:
        result = local_vlm.recognize(db, _crop_jpeg(det, 768))
    except local_vlm.LocalUnavailable as exc:
        from datetime import UTC, datetime, timedelta

        raise jobs.RetryLater(datetime.now(UTC) + timedelta(minutes=10), str(exc)) from exc
    db.refresh(det)  # the user may have accepted it meanwhile (a run takes a while)
    if det.status in ("accepted", "rejected", "merged"):
        return
    det.local_used = True
    det.local_result = result.model_dump()
    _apply_vision(db, det, result, "local")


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
