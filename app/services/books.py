"""Creating, updating and searching books."""

from __future__ import annotations

from dataclasses import dataclass, field

from rapidfuzz import fuzz
from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session

from app.models import FORMATS, AgeGroup, Author, Book, BookAuthor, Genre, Publisher, book_genres
from app.services import files
from app.services import isbn as isbnlib
from app.services.metadata import BookMeta
from app.services.text import normalize, parse_int, parse_year, sort_name


@dataclass
class BookInput:
    title: str
    subtitle: str | None = None
    authors: list[str] = field(default_factory=list)
    isbn: str | None = None
    publisher: str | None = None
    year: int | None = None
    language: str | None = None
    edition: str | None = None
    pages: int | None = None
    format: str | None = None
    description: str | None = None
    age_group_id: int | None = None
    min_age: int | None = None
    copies: int = 1
    notes: str | None = None
    genre_ids: list[int] = field(default_factory=list)
    cover_url: str | None = None  # downloaded on save when no cover exists yet

    @classmethod
    def from_form(cls, form) -> BookInput:
        def s(name: str) -> str | None:
            value = (form.get(name) or "").strip()
            return value or None

        fmt = s("format")
        return cls(
            title=s("title") or "",
            subtitle=s("subtitle"),
            authors=[a.strip() for a in form.getlist("authors") if a and a.strip()],
            isbn=s("isbn"),
            publisher=s("publisher"),
            year=parse_year(s("year")),
            language=(s("language") or "")[:10] or None,
            edition=s("edition"),
            pages=parse_int(s("pages")),
            format=fmt if fmt in FORMATS else None,
            description=s("description"),
            age_group_id=parse_int(s("age_group_id")),
            min_age=parse_int(s("min_age")),
            copies=max(1, parse_int(s("copies")) or 1),
            notes=s("notes"),
            genre_ids=[int(g) for g in form.getlist("genre_ids") if str(g).isdigit()],
            cover_url=s("cover_url"),
        )

    @classmethod
    def from_meta(cls, meta: BookMeta, genre_ids: list[int] | None = None) -> BookInput:
        return cls(
            title=meta.title, subtitle=meta.subtitle, authors=list(meta.authors),
            isbn=meta.isbn13 or meta.isbn10, publisher=meta.publisher, year=meta.year,
            language=meta.language, edition=meta.edition, pages=meta.pages,
            description=meta.description, genre_ids=genre_ids or [], cover_url=meta.cover_url,
        )

    def validate(self) -> list[str]:
        errors = []
        if not self.title:
            errors.append("Title is required.")
        if self.isbn and not isbnlib.is_valid(self.isbn):
            errors.append("The ISBN is not valid (checksum mismatch).")
        return errors


def get_or_create_author(db: Session, name: str) -> Author:
    name = " ".join(name.split())
    author = db.scalar(select(Author).where(func.lower(Author.name) == name.lower()))
    if author is None:
        author = Author(name=name, sort_name=sort_name(name))
        db.add(author)
        db.flush()
    return author


def get_or_create_publisher(db: Session, name: str | None) -> Publisher | None:
    if not name:
        return None
    name = " ".join(name.split())
    pub = db.scalar(select(Publisher).where(func.lower(Publisher.name) == name.lower()))
    if pub is None:
        pub = Publisher(name=name)
        db.add(pub)
        db.flush()
    return pub


def build_search_text(book: Book) -> str:
    parts = [
        book.title, book.subtitle, " ".join(a.name for a in book.authors),
        book.publisher.name if book.publisher else None, book.isbn13, book.isbn10,
    ]
    return normalize(" ".join(p for p in parts if p))


def apply_input(db: Session, book: Book, data: BookInput) -> Book:
    book.title = data.title
    book.subtitle = data.subtitle
    book.isbn13 = isbnlib.to_isbn13(data.isbn) if data.isbn else None
    book.isbn10 = isbnlib.to_isbn10(data.isbn) if data.isbn else None
    book.publisher = get_or_create_publisher(db, data.publisher)
    book.year = data.year
    book.language = data.language
    book.edition = data.edition
    book.pages = data.pages
    book.format = data.format
    book.description = data.description
    book.age_group = db.get(AgeGroup, data.age_group_id) if data.age_group_id else None
    book.min_age = data.min_age
    book.copies = data.copies
    book.notes = data.notes
    book.genres = list(db.scalars(select(Genre).where(Genre.id.in_(data.genre_ids)))) if data.genre_ids else []

    # Reuse existing link rows: replacing them with new objects that have the same primary key
    # in one flush would make SQLAlchemy insert before deleting.
    existing = {(link.author_id, link.role): link for link in book.author_links}
    links = []
    for position, name in enumerate(dict.fromkeys(a for a in data.authors if a)):
        author = get_or_create_author(db, name)
        link = existing.get((author.id, "author")) or BookAuthor(author=author, role="author")
        link.position = position
        if link not in links:
            links.append(link)
    links += [link for link in book.author_links if link.role != "author"]
    book.author_links = links
    if data.cover_url and not book.cover_path:
        book.cover_path = files.download_cover(data.cover_url)
    db.flush()
    book.search_text = build_search_text(book)
    return book


def create_book(db: Session, data: BookInput) -> Book:
    book = Book(title=data.title)
    db.add(book)
    apply_input(db, book, data)
    db.commit()
    return book


def delete_book(db: Session, book: Book) -> None:
    files.delete_file(book.cover_path)
    db.delete(book)
    db.commit()


def find_duplicates(
    db: Session, isbn: str | None, title: str, authors: list[str], exclude_id: int | None = None
) -> list[Book]:
    isbn13 = isbnlib.to_isbn13(isbn) if isbn else None
    norm_title = normalize(title)
    conditions = [func.word_similarity(norm_title, Book.search_text) > 0.6] if norm_title else []
    if isbn13:
        conditions.append(Book.isbn13 == isbn13)
    if not conditions:
        return []
    stmt = select(Book).where(or_(*conditions)).limit(20)
    if exclude_id:
        stmt = stmt.where(Book.id != exclude_id)
    norm_authors = {normalize(a).split(" ")[-1] for a in authors if a}
    out = []
    for book in db.scalars(stmt):
        if isbn13 and book.isbn13 == isbn13:
            out.append(book)
            continue
        same_title = fuzz.ratio(normalize(book.title), norm_title) >= 90
        book_authors = {normalize(a.name).split(" ")[-1] for a in book.authors}
        if same_title and (not norm_authors or not book_authors or norm_authors & book_authors):
            out.append(book)
    return out


def genre_with_descendants(db: Session, genre_id: int) -> list[int]:
    tree = select(Genre.id).where(Genre.id == genre_id).cte("tree", recursive=True)
    tree = tree.union_all(select(Genre.id).where(Genre.parent_id == tree.c.id))
    return list(db.scalars(select(tree.c.id)))


@dataclass
class Filters:
    q: str = ""
    genre_id: int | None = None
    age_group_id: int | None = None
    language: str | None = None
    format: str | None = None
    year_from: int | None = None
    year_to: int | None = None
    sort: str = ""
    page: int = 1
    per_page: int = 48


def _apply_filters(db: Session, stmt: Select, f: Filters) -> tuple[Select, list]:
    order_terms: list = []
    terms = normalize(f.q).split()
    if terms:
        scores = []
        for term in terms[:8]:
            sim = func.word_similarity(term, Book.search_text)
            if len(term) <= 3:
                match = Book.search_text.contains(term)
            else:
                # One typo costs a short word a larger share of its trigrams ("mores" vs "moers": 0.33).
                match = or_(Book.search_text.contains(term), sim >= (0.3 if len(term) < 8 else 0.45))
            stmt = stmt.where(match)
            scores.append(sim)
        order_terms.append(sum(scores[1:], scores[0]).desc())
    if f.genre_id:
        ids = genre_with_descendants(db, f.genre_id)
        stmt = stmt.where(
            Book.id.in_(select(book_genres.c.book_id).where(book_genres.c.genre_id.in_(ids)))
        )
    if f.age_group_id:
        stmt = stmt.where(Book.age_group_id == f.age_group_id)
    if f.language:
        stmt = stmt.where(Book.language == f.language)
    if f.format:
        stmt = stmt.where(Book.format == f.format)
    if f.year_from:
        stmt = stmt.where(Book.year >= f.year_from)
    if f.year_to:
        stmt = stmt.where(Book.year <= f.year_to)
    return stmt, order_terms


def search_books(db: Session, f: Filters) -> tuple[list[Book], int]:
    stmt, relevance = _apply_filters(db, select(Book), f)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0

    author_sort = (
        select(func.min(Author.sort_name))
        .join(BookAuthor, BookAuthor.author_id == Author.id)
        .where(and_(BookAuthor.book_id == Book.id, BookAuthor.role == "author"))
        .correlate(Book)
        .scalar_subquery()
    )
    sort = f.sort or ("relevance" if relevance else "added")
    order = {
        "title": [func.lower(Book.title)],
        "author": [author_sort.asc().nulls_last(), func.lower(Book.title)],
        "year": [Book.year.desc().nulls_last(), func.lower(Book.title)],
        "added": [Book.created_at.desc(), Book.id.desc()],
        "relevance": [*relevance, func.lower(Book.title)],
    }.get(sort, [Book.created_at.desc()])
    if sort == "relevance" and not relevance:
        order = [Book.created_at.desc()]
    page = max(1, f.page)
    stmt = stmt.order_by(*order).offset((page - 1) * f.per_page).limit(f.per_page)
    return list(db.scalars(stmt).unique()), total


def languages_in_use(db: Session) -> list[str]:
    return [
        lang for lang in db.scalars(
            select(Book.language).where(Book.language.is_not(None)).distinct().order_by(Book.language)
        )
    ]


def author_suggestions(db: Session, q: str, limit: int = 10) -> list[str]:
    q = q.strip()
    if len(q) < 2:
        return []
    stmt = (
        select(Author.name)
        .where(or_(Author.name.ilike(f"%{q}%"), func.similarity(Author.name, q) > 0.3))
        .order_by(func.similarity(Author.name, q).desc())
        .limit(limit)
    )
    return list(db.scalars(stmt))
