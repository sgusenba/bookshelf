"""Initial schema

Revision ID: 0001
Revises:
Create Date: 2026-12-09
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def ts(name: str, onupdate: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.create_table(
        "users",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("username", sa.String(100), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
    )
    op.create_table(
        "authors",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(300), nullable=False, unique=True),
        sa.Column("sort_name", sa.String(300), nullable=False),
    )
    op.create_index(
        "ix_authors_name_trgm", "authors", ["name"],
        postgresql_using="gin", postgresql_ops={"name": "gin_trgm_ops"},
    )
    op.create_table(
        "publishers",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(300), nullable=False, unique=True),
    )
    op.create_table(
        "genres",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("name_de", sa.String(200)),
        sa.Column("parent_id", sa.Integer, sa.ForeignKey("genres.id", ondelete="CASCADE")),
        sa.Column("wikipedia_slug", sa.String(300)),
        sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
    )
    op.create_index("ix_genres_parent_id", "genres", ["parent_id"])
    op.create_table(
        "age_groups",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("name_de", sa.String(100)),
        sa.Column("min_age", sa.Integer),
        sa.Column("max_age", sa.Integer),
        sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
    )
    op.create_table(
        "books",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("subtitle", sa.String(500)),
        sa.Column("isbn13", sa.String(13)),
        sa.Column("isbn10", sa.String(10)),
        sa.Column("publisher_id", sa.Integer, sa.ForeignKey("publishers.id", ondelete="SET NULL")),
        sa.Column("year", sa.Integer),
        sa.Column("language", sa.String(10)),
        sa.Column("edition", sa.String(100)),
        sa.Column("pages", sa.Integer),
        sa.Column("format", sa.String(20)),
        sa.Column("description", sa.Text),
        sa.Column("age_group_id", sa.Integer, sa.ForeignKey("age_groups.id", ondelete="SET NULL")),
        sa.Column("min_age", sa.Integer),
        sa.Column("cover_path", sa.String(300)),
        sa.Column("copies", sa.Integer, nullable=False, server_default="1"),
        sa.Column("notes", sa.Text),
        sa.Column("location_id", sa.Integer),
        sa.Column("metadata_pending", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("search_text", sa.Text, nullable=False, server_default=""),
        ts("created_at"),
        ts("updated_at"),
    )
    op.create_index("ix_books_isbn13", "books", ["isbn13"])
    op.create_index(
        "ix_books_search_trgm", "books", ["search_text"],
        postgresql_using="gin", postgresql_ops={"search_text": "gin_trgm_ops"},
    )
    op.create_table(
        "book_authors",
        sa.Column("book_id", sa.Integer, sa.ForeignKey("books.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("author_id", sa.Integer, sa.ForeignKey("authors.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("role", sa.String(30), primary_key=True, server_default="author"),
        sa.Column("position", sa.Integer, nullable=False, server_default="0"),
    )
    op.create_table(
        "book_genres",
        sa.Column("book_id", sa.Integer, sa.ForeignKey("books.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("genre_id", sa.Integer, sa.ForeignKey("genres.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_table(
        "metadata_cache",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("key", sa.String(300), nullable=False),
        sa.Column("source", sa.String(30), nullable=False),
        ts("fetched_at"),
        sa.Column("payload", JSONB),
        sa.UniqueConstraint("key", "source", name="uq_metadata_cache_key_source"),
    )
    op.create_table(
        "scan_uploads",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("image_path", sa.String(300), nullable=False),
        sa.Column("mode", sa.String(20), nullable=False, server_default="cover"),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("error", sa.Text),
        ts("created_at"),
    )
    op.create_table(
        "scan_detections",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "upload_id", sa.Integer, sa.ForeignKey("scan_uploads.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("crop_path", sa.String(300)),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("ocr_text", sa.Text),
        sa.Column("query", sa.Text),
        sa.Column("confidence", sa.Float, nullable=False, server_default="0"),
        sa.Column("status", sa.String(20), nullable=False, server_default="no_match"),
        sa.Column("book_id", sa.Integer, sa.ForeignKey("books.id", ondelete="SET NULL")),
        sa.Column("gemini_used", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("gemini_result", JSONB),
        ts("created_at"),
    )
    op.create_index("ix_scan_detections_upload_id", "scan_detections", ["upload_id"])
    op.create_index("ix_scan_detections_status", "scan_detections", ["status"])
    op.create_table(
        "scan_candidates",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "detection_id", sa.Integer, sa.ForeignKey("scan_detections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source", sa.String(30), nullable=False),
        sa.Column("isbn", sa.String(13)),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("authors", sa.String(500)),
        sa.Column("publisher", sa.String(300)),
        sa.Column("year", sa.Integer),
        sa.Column("cover_url", sa.String(500)),
        sa.Column("score", sa.Float, nullable=False, server_default="0"),
        sa.Column("payload", JSONB),
    )
    op.create_index("ix_scan_candidates_detection_id", "scan_candidates", ["detection_id"])
    op.create_table(
        "jobs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(50), nullable=False),
        sa.Column("payload", JSONB, nullable=False, server_default="{}"),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer, nullable=False, server_default="5"),
        ts("run_after"),
        sa.Column("last_error", sa.Text),
        ts("created_at"),
        ts("updated_at"),
    )
    op.create_index("ix_jobs_status_run_after", "jobs", ["status", "run_after"])
    op.create_table(
        "app_settings",
        sa.Column("key", sa.String(100), primary_key=True),
        sa.Column("value", JSONB),
    )
    op.create_table(
        "gemini_usage",
        sa.Column("day", sa.Date, primary_key=True),
        sa.Column("count", sa.Integer, nullable=False, server_default="0"),
    )


def downgrade() -> None:
    for table in [
        "gemini_usage", "app_settings", "jobs", "scan_candidates", "scan_detections", "scan_uploads",
        "metadata_cache", "book_genres", "book_authors", "books", "age_groups", "genres",
        "publishers", "authors", "users",
    ]:
        op.drop_table(table)
