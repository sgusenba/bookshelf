from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


FORMATS = ["hardcover", "paperback", "ebook", "audiobook", "other"]

book_genres = Table(
    "book_genres",
    Base.metadata,
    Column("book_id", ForeignKey("books.id", ondelete="CASCADE"), primary_key=True),
    Column("genre_id", ForeignKey("genres.id", ondelete="CASCADE"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(100), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))


class Author(Base):
    __tablename__ = "authors"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(300), unique=True)
    sort_name: Mapped[str] = mapped_column(String(300))

    __table_args__ = (
        Index("ix_authors_name_trgm", "name", postgresql_using="gin", postgresql_ops={"name": "gin_trgm_ops"}),
    )


class Publisher(Base):
    __tablename__ = "publishers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(300), unique=True)


class Genre(Base):
    __tablename__ = "genres"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    name_de: Mapped[str | None] = mapped_column(String(200))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("genres.id", ondelete="CASCADE"), index=True)
    wikipedia_slug: Mapped[str | None] = mapped_column(String(300))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    parent: Mapped[Genre | None] = relationship(remote_side=[id], back_populates="children")
    children: Mapped[list[Genre]] = relationship(back_populates="parent", order_by="Genre.sort_order")

    def label(self, lang: str) -> str:
        return (self.name_de or self.name) if lang == "de" else self.name


class AgeGroup(Base):
    __tablename__ = "age_groups"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    name_de: Mapped[str | None] = mapped_column(String(100))
    min_age: Mapped[int | None] = mapped_column(Integer)
    max_age: Mapped[int | None] = mapped_column(Integer)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    def label(self, lang: str) -> str:
        return (self.name_de or self.name) if lang == "de" else self.name


class BookAuthor(Base):
    __tablename__ = "book_authors"
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), primary_key=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("authors.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String(30), default="author", primary_key=True)
    position: Mapped[int] = mapped_column(Integer, default=0)

    author: Mapped[Author] = relationship(lazy="joined")


class Book(Base):
    __tablename__ = "books"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(500))
    subtitle: Mapped[str | None] = mapped_column(String(500))
    isbn13: Mapped[str | None] = mapped_column(String(13), index=True)
    isbn10: Mapped[str | None] = mapped_column(String(10))
    publisher_id: Mapped[int | None] = mapped_column(ForeignKey("publishers.id", ondelete="SET NULL"))
    year: Mapped[int | None] = mapped_column(Integer)
    language: Mapped[str | None] = mapped_column(String(10))
    edition: Mapped[str | None] = mapped_column(String(100))
    pages: Mapped[int | None] = mapped_column(Integer)
    format: Mapped[str | None] = mapped_column(String(20))
    description: Mapped[str | None] = mapped_column(Text)
    age_group_id: Mapped[int | None] = mapped_column(ForeignKey("age_groups.id", ondelete="SET NULL"))
    min_age: Mapped[int | None] = mapped_column(Integer)
    cover_path: Mapped[str | None] = mapped_column(String(300))
    copies: Mapped[int] = mapped_column(Integer, default=1)
    notes: Mapped[str | None] = mapped_column(Text)
    location_id: Mapped[int | None] = mapped_column(Integer)  # reserved for the later location feature
    metadata_pending: Mapped[bool] = mapped_column(Boolean, default=False)
    search_text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    publisher: Mapped[Publisher | None] = relationship(lazy="joined")
    age_group: Mapped[AgeGroup | None] = relationship(lazy="joined")
    author_links: Mapped[list[BookAuthor]] = relationship(
        order_by="BookAuthor.position", cascade="all, delete-orphan", lazy="selectin"
    )
    genres: Mapped[list[Genre]] = relationship(secondary=book_genres, lazy="selectin")

    __table_args__ = (
        Index(
            "ix_books_search_trgm",
            "search_text",
            postgresql_using="gin",
            postgresql_ops={"search_text": "gin_trgm_ops"},
        ),
    )

    @property
    def authors(self) -> list[Author]:
        return [link.author for link in self.author_links if link.role == "author"]

    @property
    def author_names(self) -> str:
        return ", ".join(a.name for a in self.authors)


class MetadataCache(Base):
    __tablename__ = "metadata_cache"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(30))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    payload: Mapped[dict | None] = mapped_column(JSONB)

    __table_args__ = (UniqueConstraint("key", "source", name="uq_metadata_cache_key_source"),)


class ScanUpload(Base):
    __tablename__ = "scan_uploads"
    id: Mapped[int] = mapped_column(primary_key=True)
    image_path: Mapped[str] = mapped_column(String(300))
    mode: Mapped[str] = mapped_column(String(20), default="cover")  # cover | shelf
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|processing|done|failed
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    detections: Mapped[list[ScanDetection]] = relationship(
        back_populates="upload", cascade="all, delete-orphan", order_by="ScanDetection.id"
    )


class ScanDetection(Base):
    __tablename__ = "scan_detections"
    id: Mapped[int] = mapped_column(primary_key=True)
    upload_id: Mapped[int] = mapped_column(ForeignKey("scan_uploads.id", ondelete="CASCADE"), index=True)
    crop_path: Mapped[str | None] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(20))  # barcode | spine | cover
    ocr_text: Mapped[str | None] = mapped_column(Text)
    query: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    # matched | needs_review | no_match | accepted | rejected | merged
    status: Mapped[str] = mapped_column(String(20), default="no_match", index=True)
    book_id: Mapped[int | None] = mapped_column(ForeignKey("books.id", ondelete="SET NULL"))
    gemini_used: Mapped[bool] = mapped_column(Boolean, default=False)
    gemini_result: Mapped[dict | None] = mapped_column(JSONB)
    local_used: Mapped[bool] = mapped_column(Boolean, default=False)
    local_result: Mapped[dict | None] = mapped_column(JSONB)
    # Perceptual hash of the crop, to find photos of the same book.
    image_hash: Mapped[str | None] = mapped_column(String(16))
    # Set (with status "merged") when this detection was folded into an earlier one of the same book.
    merged_into_id: Mapped[int | None] = mapped_column(
        ForeignKey("scan_detections.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    upload: Mapped[ScanUpload] = relationship(back_populates="detections")
    merged: Mapped[list[ScanDetection]] = relationship(
        foreign_keys=[merged_into_id], order_by="ScanDetection.id", lazy="selectin"
    )
    candidates: Mapped[list[ScanCandidate]] = relationship(
        cascade="all, delete-orphan", order_by="ScanCandidate.score.desc()", lazy="selectin"
    )


class ScanCandidate(Base):
    __tablename__ = "scan_candidates"
    id: Mapped[int] = mapped_column(primary_key=True)
    detection_id: Mapped[int] = mapped_column(
        ForeignKey("scan_detections.id", ondelete="CASCADE"), index=True
    )
    source: Mapped[str] = mapped_column(String(30))
    isbn: Mapped[str | None] = mapped_column(String(13))
    title: Mapped[str] = mapped_column(String(500))
    authors: Mapped[str | None] = mapped_column(String(500))
    publisher: Mapped[str | None] = mapped_column(String(300))
    year: Mapped[int | None] = mapped_column(Integer)
    cover_url: Mapped[str | None] = mapped_column(String(500))
    score: Mapped[float] = mapped_column(Float, default=0.0)
    payload: Mapped[dict | None] = mapped_column(JSONB)


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(50))
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|running|done|failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (Index("ix_jobs_status_run_after", "status", "run_after"),)


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSONB)


class GeminiUsage(Base):
    __tablename__ = "gemini_usage"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)
