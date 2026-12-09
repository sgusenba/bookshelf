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
