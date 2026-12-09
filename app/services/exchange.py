"""CSV/JSON export and import of the whole catalog."""

import csv
import io
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AgeGroup, Book, Genre
from app.services import books as booksvc
from app.services import isbn as isbnlib
from app.services.text import normalize, parse_int, parse_year

FIELDS = [
    "title", "subtitle", "authors", "isbn13", "isbn10", "publisher", "year", "language", "edition",
    "pages", "format", "age_group", "min_age", "genres", "copies", "notes", "description", "added",
]
SEP = "; "
PATH_SEP = " > "


def _genre_paths(db: Session) -> dict[int, str]:
    genres = {g.id: g for g in db.scalars(select(Genre))}
    paths: dict[int, str] = {}

    def path(g: Genre) -> str:
        if g.id not in paths:
            parent = genres.get(g.parent_id) if g.parent_id else None
            paths[g.id] = f"{path(parent)}{PATH_SEP}{g.name}" if parent else g.name
        return paths[g.id]

    for g in genres.values():
        path(g)
    return paths


def book_rows(db: Session) -> list[dict[str, Any]]:
    paths = _genre_paths(db)
    rows = []
    for b in db.scalars(select(Book).order_by(Book.id)):
        rows.append({
            "title": b.title, "subtitle": b.subtitle, "authors": SEP.join(a.name for a in b.authors),
            "isbn13": b.isbn13, "isbn10": b.isbn10, "publisher": b.publisher.name if b.publisher else None,
            "year": b.year, "language": b.language, "edition": b.edition, "pages": b.pages,
            "format": b.format, "age_group": b.age_group.name if b.age_group else None,
            "min_age": b.min_age, "genres": SEP.join(paths[g.id] for g in b.genres),
            "copies": b.copies, "notes": b.notes, "description": b.description,
            "added": b.created_at.isoformat() if b.created_at else None,
        })
    return rows


def export_csv(db: Session) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=FIELDS)
    writer.writeheader()
    for row in book_rows(db):
        writer.writerow({k: ("" if v is None else v) for k, v in row.items()})
    return out.getvalue()


def export_json(db: Session) -> str:
    return json.dumps({"format": "bookshelf-export", "version": 1, "books": book_rows(db)},
                      ensure_ascii=False, indent=1)


def parse_upload(content: bytes, filename: str) -> list[dict[str, Any]]:
    text = content.decode("utf-8-sig")
    if filename.lower().endswith(".json") or text.lstrip().startswith(("{", "[")):
        data = json.loads(text)
        return data["books"] if isinstance(data, dict) else data
    return list(csv.DictReader(io.StringIO(text)))


def import_rows(db: Session, rows: list[dict[str, Any]], skip_existing_isbn: bool = True) -> tuple[int, int]:
    """Returns (created, skipped)."""
    by_path = {normalize(p): gid for gid, p in _genre_paths(db).items()}
    by_name: dict[str, int] = {}
    for g in db.scalars(select(Genre)):
        by_name.setdefault(normalize(g.name), g.id)
        if g.name_de:
            by_name.setdefault(normalize(g.name_de), g.id)
    ages = {normalize(a.name): a.id for a in db.scalars(select(AgeGroup))}
    ages.update({normalize(a.name_de): a.id for a in db.scalars(select(AgeGroup)) if a.name_de})

    created = skipped = 0
    for row in rows:
        def get(key: str, row: dict = row) -> str | None:
            value = row.get(key)
            value = str(value).strip() if value is not None else ""
            return value or None

        title = get("title")
        if not title:
            skipped += 1
            continue
        isbn = get("isbn13") or get("isbn10") or get("isbn")
        if isbn and not isbnlib.is_valid(isbn):
            isbn = None
        if isbn and skip_existing_isbn and db.scalar(
            select(Book.id).where(Book.isbn13 == isbnlib.to_isbn13(isbn))
        ):
            skipped += 1
            continue
        genre_ids = []
        for part in (get("genres") or "").split(";"):
            key = normalize(part)
            gid = by_path.get(key) or by_name.get(normalize(part.split(">")[-1]))
            if gid and gid not in genre_ids:
                genre_ids.append(gid)
        data = booksvc.BookInput(
            title=title, subtitle=get("subtitle"),
            authors=[a.strip() for a in (get("authors") or "").split(";") if a.strip()],
            isbn=isbn, publisher=get("publisher"), year=parse_year(get("year")),
            language=get("language"), edition=get("edition"), pages=parse_int(get("pages")),
            format=get("format"), description=get("description"),
            age_group_id=ages.get(normalize(get("age_group"))), min_age=parse_int(get("min_age")),
            copies=parse_int(get("copies")) or 1, notes=get("notes"), genre_ids=genre_ids,
        )
        book = Book(title=title)
        db.add(book)
        booksvc.apply_input(db, book, data)
        created += 1
        if created % 200 == 0:
            db.commit()
    db.commit()
    return created, skipped
