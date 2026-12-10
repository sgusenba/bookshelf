"""End-to-end tests against a real PostgreSQL database (see conftest.py)."""

import io
import json

from PIL import Image, ImageDraw
from sqlalchemy import delete, func, select

from app.models import Book, Genre, Job, ScanDetection, ScanUpload


def _genre(db, path: str) -> Genre:
    """Find a genre by its path, e.g. "Fiction/Speculative fiction/Fantasy" (or a unique name)."""
    parent = None
    for name in path.split("/"):
        stmt = select(Genre).where(Genre.name == name)
        if parent is not None:
            stmt = stmt.where(Genre.parent_id == parent.id)
        elif "/" in path:
            stmt = stmt.where(Genre.parent_id.is_(None))
        parent = db.scalars(stmt.order_by(Genre.id)).first()
    return parent


FANTASY = "Fiction/Speculative fiction/Fantasy"


def _add(client, **fields) -> int:
    data = {"title": "Untitled", "authors": [], "genre_ids": [], **fields}
    r = client.post("/books", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text[:500]
    return int(r.headers["location"].rsplit("/", 1)[-1])


def test_login_required(database):
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as anon:
        r = anon.get("/", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/login")
        assert anon.post("/login", data={"username": "admin", "password": "nope"}).status_code == 401
        assert anon.get("/health").text == "ok"


def test_seeded_taxonomy(db):
    assert db.scalar(select(func.count(Genre.id))) > 300
    fantasy = _genre(db, FANTASY)
    assert fantasy is not None and fantasy.label("de") == "Fantasy"
    assert _genre(db, "Fiction").label("de") == "Belletristik"
    assert _genre(db, FANTASY + "/Contemporary/Urban").label("de") == "Urban Fantasy"


def test_create_search_filter_edit_delete(client, db):
    fantasy = _genre(db, FANTASY)
    urban = _genre(db, FANTASY + "/Contemporary/Urban")
    book_id = _add(client, title="Die Stadt der träumenden Bücher", authors=["Walter Moers"],
                   publisher="Piper", year="2004", isbn="3-492-04581-2", genre_ids=[str(urban.id)],
                   language="de", format="hardcover")
    other = _add(client, title="Kochen für Anfänger", authors=["Eva Koch"], genre_ids=[str(_genre(db, "Cookbook").id)])

    # Typo-tolerant search over title and author
    page = client.get("/", params={"q": "traeumenden moers", "view": "table"}).text
    assert "Die Stadt der träumenden Bücher" in page and "Kochen" not in page
    assert "Die Stadt" in client.get("/", params={"q": "Mores"}).text

    # Filtering by a parent genre includes sub-genres
    page = client.get("/", params={"genre": fantasy.id, "view": "table"}).text
    assert "Die Stadt" in page and "Kochen" not in page

    # Edit keeps authors unique and updates the search text
    r = client.post(f"/books/{book_id}", data={
        "title": "Die Stadt der Träumenden Bücher", "authors": ["Walter Moers", "Walter Moers", "Lena Bild"],
        "genre_ids": [str(urban.id)], "copies": "2",
    }, follow_redirects=False)
    assert r.status_code == 303
    db.expire_all()
    book = db.get(Book, book_id)
    assert [a.name for a in book.authors] == ["Walter Moers", "Lena Bild"]
    assert book.copies == 2 and "bild" in book.search_text

    detail = client.get(f"/books/{book_id}", headers={"Accept-Language": "de"}).text
    assert "Exemplare" in detail

    assert client.post(f"/books/{other}/delete", follow_redirects=False).status_code == 303
    assert db.get(Book, other) is None or db.refresh(db.get(Book, other)) is None


def test_duplicate_warning(client):
    _add(client, title="Momo", authors=["Michael Ende"], isbn="9783522202602")
    r = client.post("/books", data={"title": "Momo", "authors": ["Michael Ende"]})
    assert r.status_code == 200 and "already be on your shelf" in r.text
    r = client.post("/books", data={"title": "Momo", "authors": ["Michael Ende"], "confirm_duplicate": "1"},
                    follow_redirects=False)
    assert r.status_code == 303


def test_invalid_isbn_rejected(client):
    r = client.post("/books", data={"title": "X", "isbn": "9783551551673"})
    assert r.status_code == 422


def test_isbn_lookup_prefills_form(client, offline_sources):
    r = client.get("/isbn", params={"isbn": "3-551-55167-7"})
    assert r.status_code == 200
    assert "Harry Potter und der Stein der Weisen" in r.text
    assert "J. K. Rowling" in r.text
    assert "please check" in r.text  # genre suggestions from subjects


def test_scanned_isbn_is_added_immediately(client, db, offline_sources):
    db.query(Book).filter(Book.isbn13 == "9783551551672").delete()
    db.commit()
    r = client.post("/isbn/add", data={"isbn": "3-551-55167-7", "rapid": "1"}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"].startswith("/scan?rapid=1&added=")
    book_id = int(r.headers["location"].rsplit("=", 1)[-1])
    db.expire_all()
    book = db.get(Book, book_id)
    assert book.title == "Harry Potter und der Stein der Weisen"
    assert book.genres  # suggested from the subjects

    # Scanning the same book again shows the form with the duplicate warning instead.
    r = client.post("/isbn/add", data={"isbn": "9783551551672"}, follow_redirects=False)
    assert r.headers["location"].startswith("/isbn?isbn=9783551551672")
    assert db.scalar(select(func.count(Book.id)).where(Book.isbn13 == "9783551551672")) == 1
    db.delete(book)  # later tests expect this ISBN not to be in the library yet
    db.commit()


def test_scanned_isbn_without_details_opens_form(client, db, offline_sources):
    r = client.post("/isbn/add", data={"isbn": "0131103628"}, follow_redirects=False)
    assert r.headers["location"].startswith("/isbn?isbn=9780131103627")
    assert not db.scalar(select(Book).where(Book.isbn13 == "9780131103627"))


def test_offline_lookup_saves_pending(client, db, monkeypatch):
    from app.services import metadata

    def boom(*_args):
        raise OSError("network down")

    for source in metadata.SOURCES:
        monkeypatch.setitem(metadata.ISBN_PROVIDERS, source, boom)
    r = client.get("/isbn", params={"isbn": "9780306406157"})
    assert "fetch details later" in r.text
    r = client.post("/isbn/pending", data={"isbn": "9780306406157"}, follow_redirects=False)
    book_id = int(r.headers["location"].rsplit("/", 1)[-1])
    db.expire_all()
    assert db.get(Book, book_id).metadata_pending
    assert db.scalar(select(func.count(Job.id)).where(Job.kind == "refresh_metadata")) >= 1


def test_genre_merge_and_delete(client, db):
    a = Genre(name="Test A")
    b = Genre(name="Test B")
    db.add_all([a, b])
    db.commit()
    a_id, b_id = a.id, b.id
    book_id = _add(client, title="Genre test book", genre_ids=[str(a_id)])
    assert client.post(f"/genres/{a_id}/merge", data={"target_id": b_id}, follow_redirects=False).status_code == 303
    db.expire_all()
    assert db.scalar(select(func.count(Genre.id)).where(Genre.id == a_id)) == 0
    assert [g.name for g in db.get(Book, book_id).genres] == ["Test B"]
    assert client.post(f"/genres/{b_id}/delete", follow_redirects=False).status_code == 303


def test_export_import_roundtrip(client, db):
    _add(client, title="Export me", authors=["Ex Porter"], genre_ids=[str(_genre(db, "Poetry").id)])
    exported = client.get("/export.json")
    assert exported.status_code == 200
    data = json.loads(exported.text)
    row = next(b for b in data["books"] if b["title"] == "Export me")
    assert row["genres"] == "Other forms > Poetry"
    row["title"] = "Imported again"
    r = client.post("/import", files={"file": ("x.json", json.dumps({"books": [row]}), "application/json")},
                    follow_redirects=False)
    assert r.status_code == 303
    book = db.scalar(select(Book).where(Book.title == "Imported again"))
    assert book and [g.name for g in book.genres] == ["Poetry"] and book.author_names == "Ex Porter"
    assert "Export me" in client.get("/export.csv").text


def _jpeg(text: str = "") -> bytes:
    img = Image.new("RGB", (600, 900), "white")
    if text:
        ImageDraw.Draw(img).text((50, 400), text, fill="black")
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    return buf.getvalue()


def test_photo_pipeline_with_barcode_and_review(client, db, offline_sources, monkeypatch):
    from app.recognition import pipeline
    from app.services import jobs
    from app.worker import run_job

    db.execute(delete(Job))  # jobs left over from other tests
    db.commit()
    monkeypatch.setattr("app.recognition.barcode.find_isbns", lambda img: ["9783551551672"])
    r = client.post("/photos", data={"mode": "cover"}, files={"photos": ("back.jpg", _jpeg(), "image/jpeg")},
                    follow_redirects=False)
    assert r.status_code == 303
    job = jobs.claim(db)
    assert job.kind == "process_upload"
    run_job(db, job)

    db.expire_all()
    det = db.scalars(select(ScanDetection).order_by(ScanDetection.id.desc())).first()
    assert det.kind == "barcode" and det.status == "matched" and det.confidence == 1.0
    assert "Harry Potter" in client.get("/review").text

    cand = det.candidates[0]
    r = client.post(f"/review/{det.id}/accept/{cand.id}", follow_redirects=False)
    assert r.status_code == 303
    db.expire_all()
    det = db.get(ScanDetection, det.id)
    assert det.status == "accepted" and det.book_id
    assert db.get(Book, det.book_id).isbn13 == "9783551551672"

    upload = db.get(ScanUpload, det.upload_id)
    assert upload.status == "done"
    assert pipeline.open_detections(db, "accepted")


def test_photo_without_text_goes_to_no_match(client, db, offline_sources, monkeypatch):
    from app.services import jobs
    from app.worker import run_job

    db.execute(delete(Job))
    db.commit()
    monkeypatch.setattr("app.recognition.barcode.find_isbns", lambda img: [])
    monkeypatch.setattr("app.recognition.ocr.available", lambda: False)
    client.post("/photos", data={"mode": "shelf"}, files={"photos": ("shelf.jpg", _jpeg(), "image/jpeg")})
    run_job(db, jobs.claim(db))
    db.expire_all()
    det = db.scalars(select(ScanDetection).order_by(ScanDetection.id.desc())).first()
    assert det.status == "no_match"
    # Searching again by hand finds the book
    client.post(f"/review/{det.id}/search", data={"q": "Harry Potter Stein Weisen"})
    db.expire_all()
    det = db.get(ScanDetection, det.id)
    assert det.candidates and "Harry Potter" in det.candidates[0].title


def test_gemini_budget_is_enforced(db, monkeypatch):
    from app.config import get_settings
    from app.recognition import gemini

    monkeypatch.setattr(get_settings(), "gemini_daily_budget", 2)
    assert gemini._reserve(db) and gemini._reserve(db)
    assert not gemini._reserve(db)
    assert gemini.usage_today(db) == 2


def test_settings_and_language(client):
    r = client.post("/settings/recognition", data={"auto_accept": "1"}, follow_redirects=False)
    assert r.status_code == 303
    client.get("/lang/de?next=/settings")
    page = client.get("/settings").text
    assert "Einstellungen" in page and "Foto-Erkennung" in page
    client.get("/lang/en?next=/")


# --- Duplicate photos are merged ---------------------------------------------------------------

def _noise_jpeg(seed: int) -> bytes:
    import numpy as np

    rng = np.random.default_rng(seed)
    img = Image.fromarray(rng.integers(0, 255, size=(60, 40, 3), dtype=np.uint8)).resize((600, 900))
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    return buf.getvalue()


def _process(client, db, image: bytes, mode: str = "cover") -> ScanUpload:
    from app.services import jobs
    from app.worker import VISION_KINDS, run_job

    db.commit()  # a fresh transaction, so the new job is not "in the future"
    client.post("/photos", data={"mode": mode}, files={"photos": ("p.jpg", image, "image/jpeg")})
    job = jobs.claim(db, exclude=VISION_KINDS)
    run_job(db, job)
    db.expire_all()
    return db.get(ScanUpload, job.payload["upload_id"])


def _fake_ocr(monkeypatch, text: str) -> None:
    from app.recognition.ocr import OcrLine

    monkeypatch.setattr("app.recognition.ocr.available", lambda: True)
    monkeypatch.setattr("app.recognition.ocr.read_crop",
                        lambda *a, **k: ([OcrLine(part, 40, 90) for part in text.split(" | ")], 0))


def _clean_scans(db) -> None:
    from app.services import app_settings

    app_settings.set_value(db, "auto_accept_matches", False)
    db.execute(delete(Job))
    db.execute(delete(ScanUpload))
    db.commit()


def test_same_photo_twice_is_merged_and_can_be_separated(client, db, offline_sources, monkeypatch):
    _clean_scans(db)
    monkeypatch.setattr("app.recognition.barcode.find_isbns", lambda img: [])
    monkeypatch.setattr("app.recognition.pipeline._cover_boost", lambda crop, det: None)
    _fake_ocr(monkeypatch, "HARRY POTTER | und der Stein der Weisen")
    photo = _noise_jpeg(1)
    first = _process(client, db, photo).detections[0]
    second = _process(client, db, photo).detections[0]
    assert second.status == "merged" and second.merged_into_id == first.id
    first = db.get(ScanDetection, first.id)
    assert [m.id for m in first.merged] == [second.id]
    assert "Combined from 2 photos" in client.get("/review").text
    assert "1 combined with earlier photos" in client.get("/photos").text

    assert client.post(f"/review/{second.id}/separate", follow_redirects=False).status_code == 303
    db.expire_all()
    second = db.get(ScanDetection, second.id)
    assert second.merged_into_id is None and second.status in ("matched", "needs_review")


def test_different_books_that_look_alike_are_not_merged(client, db, offline_sources, monkeypatch):
    _clean_scans(db)
    monkeypatch.setattr("app.recognition.barcode.find_isbns", lambda img: [])
    photo = _noise_jpeg(2)
    _fake_ocr(monkeypatch, "Die Chroniken von Narnia | Band 1")
    first = _process(client, db, photo).detections[0]
    _fake_ocr(monkeypatch, "Kochbuch für Einsteiger | Vegetarisch")
    second = _process(client, db, photo).detections[0]
    assert second.merged_into_id is None and second.status != "merged"
    assert first.status != "merged"


def test_cover_and_barcode_of_same_book_are_combined(client, db, offline_sources, monkeypatch):
    _clean_scans(db)
    monkeypatch.setattr("app.recognition.pipeline._cover_boost", lambda crop, det: None)
    monkeypatch.setattr("app.recognition.barcode.find_isbns", lambda img: [])
    _fake_ocr(monkeypatch, "HARRY POTTER | und der Stein der Weisen")  # no author: unsure
    cover = _process(client, db, _noise_jpeg(3)).detections[0]
    assert cover.status == "needs_review" and cover.candidates
    monkeypatch.setattr("app.recognition.barcode.find_isbns", lambda img: ["9783551551672"])
    back = _process(client, db, _noise_jpeg(4)).detections[0]
    assert back.kind == "barcode" and back.status == "merged" and back.merged_into_id == cover.id
    cover = db.get(ScanDetection, cover.id)
    assert cover.status == "matched" and cover.confidence == 1.0


def test_independent_photos_strengthen_the_same_candidate(db):
    from app.models import ScanCandidate
    from app.recognition import pipeline
    from app.services.metadata import BookMeta

    meta = BookMeta(source="dnb", title="Der Schwarm", authors=["Frank Schätzing"], isbn13="9783462033748")

    def det(text: str, score: float) -> ScanDetection:
        d = ScanDetection(kind="spine", ocr_text=text, status="needs_review", confidence=score)
        d.candidates.append(ScanCandidate(source="dnb", title=meta.title, isbn=meta.isbn13, score=score,
                                          payload=meta.to_dict()))
        return d

    a, b = det("SCHW | Fischer", 0.7), det("Sch tzing | Roman", 0.7)
    pipeline.merge_detections(db, a, b)
    assert b.status == "merged"
    assert a.confidence >= 0.9 and a.status == "matched"

    c, d = det("SCHW | Fischer", 0.7), det("SCHW | Fischer", 0.7)  # the same photo again: no extra evidence
    pipeline.merge_detections(db, c, d)
    assert c.confidence == 0.7
    db.rollback()


def test_gemini_can_be_configured_in_the_app(client, db, monkeypatch):
    from app.recognition import gemini
    from app.services import app_settings

    checked = []

    def fake_check(key, model):
        checked.append((key, model))
        if key == "bad-key-123456":
            raise gemini.InvalidKey("API key not valid")

    monkeypatch.setattr(gemini, "check_key", fake_check)
    assert not gemini.configured(db)
    assert "Enter a key to switch Gemini on." in client.get("/settings").text

    r = client.post("/settings/gemini", data={"api_key": "bad-key-123456", "model": "gemini-flash-latest",
                                               "daily_budget": "20", "gemini_enabled": "1"}, follow_redirects=False)
    assert r.status_code == 303
    db.expire_all()
    assert not gemini.configured(db)
    assert "Google rejected the key" in client.get("/settings").text

    client.post("/settings/gemini", data={"api_key": "AIzaSecretKeyABCD", "model": "gemini-flash-lite-latest",
                                          "daily_budget": "50", "gemini_enabled": "1"})
    db.expire_all()
    assert gemini.api_key(db) == "AIzaSecretKeyABCD" and gemini.key_source(db) == "app"
    assert gemini.model(db) == "gemini-flash-lite-latest" and gemini.daily_budget(db) == 50
    assert gemini.enabled(db)
    page = client.get("/settings").text
    assert "AIzaSecretKeyABCD" not in page
    assert "…ABCD" in page, page[page.find("API key"):page.find("API key") + 600]
    assert " of 50 requests" in page  # earlier tests may have used some of today's budget

    # An empty key field keeps the saved key; the budget is range-checked
    client.post("/settings/gemini", data={"api_key": "", "model": "gemini-flash-lite-latest", "daily_budget": "0"})
    db.expire_all()
    assert gemini.daily_budget(db) == 50 and gemini.api_key(db) == "AIzaSecretKeyABCD"

    client.post("/settings/gemini", data={"remove_key": "1", "model": "gemini-flash-latest", "daily_budget": "20",
                                          "gemini_enabled": "1"})
    db.expire_all()
    assert not gemini.configured(db) and not gemini.enabled(db)
    assert app_settings.get(db, "gemini_model") is None and app_settings.get(db, "gemini_daily_budget") is None


# --- Local vision model (Ollama) ---------------------------------------------------------------

def _fake_ollama(monkeypatch, *, running=True, models=("qwen3-vl:2b-instruct",)):
    from app.recognition import local_vlm

    st = local_vlm.Status(reachable=running, version="test", models={m: 2_000_000_000 for m in models})
    monkeypatch.setattr(local_vlm, "status", lambda force=False: st)
    return local_vlm


def test_local_model_is_asked_before_gemini(client, db, offline_sources, monkeypatch):
    from app.recognition import gemini
    from app.recognition.gemini import GeminiBook
    from app.services import app_settings, jobs
    from app.worker import VISION_KINDS, run_job

    _clean_scans(db)
    local_vlm = _fake_ollama(monkeypatch)
    app_settings.set_value(db, "gemini_api_key", "AIzaTestKey12345")
    app_settings.set_value(db, "gemini_enabled", True)
    monkeypatch.setattr(gemini, "recognize", lambda *a: (_ for _ in ()).throw(AssertionError("Gemini must wait")))
    asked = []

    def fake_local(db_, image_bytes):
        asked.append(len(image_bytes))
        return GeminiBook(title="Harry Potter und der Stein der Weisen", authors=["J. K. Rowling"], confidence=0.9)

    monkeypatch.setattr(local_vlm, "recognize", fake_local)
    monkeypatch.setattr("app.recognition.barcode.find_isbns", lambda img: [])
    monkeypatch.setattr("app.recognition.ocr.available", lambda: False)
    det = _process(client, db, _noise_jpeg(10)).detections[0]
    assert det.status == "no_match"

    # The main worker leaves the slow job to the vision worker
    db.commit()
    assert jobs.claim(db, exclude=VISION_KINDS) is None
    job = jobs.claim(db, only=VISION_KINDS)
    assert job.kind == "local_detection"
    run_job(db, job)
    db.expire_all()
    det = db.get(ScanDetection, det.id)
    assert asked and det.local_used and det.local_result["title"].startswith("Harry Potter")
    assert det.status == "matched" and "Harry Potter" in det.candidates[0].title
    assert not jobs.pending_exists(db, "gemini_detection", "detection_id", det.id)  # sure now: no Gemini needed
    page = client.get("/review").text
    assert "Local model" in page and "Ask local model" in page

    app_settings.set_value(db, "gemini_api_key", None)
    app_settings.set_value(db, "gemini_enabled", False)


def test_unsure_after_local_model_goes_on_to_gemini(client, db, offline_sources, monkeypatch):
    from app.recognition.gemini import GeminiBook
    from app.services import app_settings, jobs
    from app.worker import VISION_KINDS, run_job

    _clean_scans(db)
    local_vlm = _fake_ollama(monkeypatch)
    monkeypatch.setattr(local_vlm, "recognize", lambda *a: GeminiBook(title="Unreadable", confidence=0.1))
    app_settings.set_value(db, "gemini_api_key", "AIzaTestKey12345")
    app_settings.set_value(db, "gemini_enabled", True)
    monkeypatch.setattr("app.recognition.barcode.find_isbns", lambda img: [])
    monkeypatch.setattr("app.recognition.ocr.available", lambda: False)
    det = _process(client, db, _noise_jpeg(11)).detections[0]
    db.commit()
    run_job(db, jobs.claim(db, only=VISION_KINDS))
    db.expire_all()
    det = db.get(ScanDetection, det.id)
    assert det.local_used and det.status in ("needs_review", "no_match")
    assert jobs.pending_exists(db, "gemini_detection", "detection_id", det.id)
    app_settings.set_value(db, "gemini_api_key", None)
    app_settings.set_value(db, "gemini_enabled", False)


def test_local_model_offline_retries_later(client, db, offline_sources, monkeypatch):
    from app.services import jobs
    from app.worker import VISION_KINDS, run_job

    _clean_scans(db)
    local_vlm = _fake_ollama(monkeypatch)

    def down(*_a):
        raise local_vlm.LocalUnavailable("Ollama is not reachable")

    monkeypatch.setattr(local_vlm, "recognize", down)
    monkeypatch.setattr("app.recognition.barcode.find_isbns", lambda img: [])
    monkeypatch.setattr("app.recognition.ocr.available", lambda: False)
    det = _process(client, db, _noise_jpeg(12)).detections[0]
    db.commit()
    job = jobs.claim(db, only=VISION_KINDS)
    job_id = job.id
    run_job(db, job)
    db.expire_all()
    job = db.get(Job, job_id)
    assert job.status == "queued"  # postponed, not failed
    assert not db.get(ScanDetection, det.id).local_used


def test_local_model_settings(client, db, monkeypatch):
    from app.services import app_settings, jobs

    _fake_ollama(monkeypatch, running=False)
    page = client.get("/settings").text
    assert "Local image recognition" in page and "not running" in page

    _fake_ollama(monkeypatch, models=("qwen3-vl:2b-instruct", "gemma3:4b"))
    page = client.get("/settings").text
    assert "gemma3:4b" in page and "in use" in page
    client.post("/settings/local", data={"model": "gemma3:4b", "local_enabled": "1"})
    db.expire_all()
    assert app_settings.get(db, "local_model") == "gemma3:4b"
    client.post("/settings/local/pull", data={"model": "qwen2.5vl:3b"})
    assert jobs.pending_exists(db, "local_pull", "model", "qwen2.5vl:3b")
    client.post("/settings/local/pull", data={"model": "bad name; rm -rf"})
    assert not jobs.pending_exists(db, "local_pull", "model", "bad name; rm -rf")
    client.post("/settings/local", data={"model": "", "local_enabled": "1"})
    db.execute(delete(Job))
    db.commit()
