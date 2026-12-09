"""Test setup. Database tests need BOOKSHELF_TEST_DATABASE_URL (a throwaway database!)."""

import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TEST_URL = os.environ.get("BOOKSHELF_TEST_DATABASE_URL")
PASSWORD = "correct horse battery"


def _clear_caches() -> None:
    from app import db
    from app.config import get_settings

    get_settings.cache_clear()
    db.get_engine.cache_clear()
    db.session_factory.cache_clear()


@pytest.fixture(scope="session")
def database(tmp_path_factory):
    if not TEST_URL:
        pytest.skip("BOOKSHELF_TEST_DATABASE_URL is not set")
    os.environ["BOOKSHELF_DATABASE_URL"] = TEST_URL
    os.environ["BOOKSHELF_DATA_DIR"] = str(tmp_path_factory.mktemp("data"))
    os.environ["BOOKSHELF_SECRET_KEY"] = "test-secret"
    os.environ["BOOKSHELF_SECURE_COOKIES"] = "false"
    os.environ.pop("BOOKSHELF_GEMINI_API_KEY", None)
    _clear_caches()

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    engine = create_engine(TEST_URL)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")

    from app.db import session_factory
    from app.services.auth import set_password
    from app.services.seed import seed_age_groups, seed_genres

    with session_factory()() as s:
        seed_genres(s)
        seed_age_groups(s)
        set_password(s, "admin", PASSWORD)
    yield


@pytest.fixture
def db(database):
    from app.db import session_factory

    with session_factory()() as session:
        yield session


@pytest.fixture
def client(database):
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        r = c.post("/login", data={"username": "admin", "password": PASSWORD, "next": "/"}, follow_redirects=False)
        assert r.status_code == 303
        yield c


@pytest.fixture
def offline_sources(monkeypatch):
    """Replace all network calls to book sources with canned data."""
    from app.services import metadata
    from app.services.metadata import BookMeta

    books = {
        "9783551551672": BookMeta(
            source="dnb", title="Harry Potter und der Stein der Weisen", authors=["J. K. Rowling"],
            publisher="Carlsen", year=1998, language="de", isbn13="9783551551672",
            subjects=["Kinderbuch", "Fantasy"],
        ),
    }

    def fake_isbn(client, isbn):
        return books.get(isbn)

    def fake_search(client, query, limit):
        q = query.lower()
        return [m for m in books.values() if any(w in m.title.lower() for w in q.split() if len(w) > 3)]

    for source in metadata.SOURCES:
        monkeypatch.setitem(metadata.ISBN_PROVIDERS, source, fake_isbn if source == "dnb" else (lambda c, i: None))
        monkeypatch.setitem(metadata.SEARCH_PROVIDERS, source, fake_search if source == "dnb" else (lambda c, q, n: []))
    monkeypatch.setattr("app.services.files.download_cover", lambda url: None)
    return books


@pytest.fixture(autouse=True)
def no_local_model(monkeypatch):
    """Tests never talk to a real Ollama (one may run on the test machine); tests that need it fake it."""
    from app.recognition import local_vlm

    monkeypatch.setattr(local_vlm, "status", lambda force=False: local_vlm.Status())
