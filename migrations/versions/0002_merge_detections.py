"""Merge detections of the same book

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-09
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("scan_detections", sa.Column("image_hash", sa.String(16)))
    op.add_column(
        "scan_detections",
        sa.Column("merged_into_id", sa.Integer, sa.ForeignKey("scan_detections.id", ondelete="SET NULL")),
    )
    op.create_index("ix_scan_detections_merged_into_id", "scan_detections", ["merged_into_id"])


def downgrade() -> None:
    op.execute("UPDATE scan_detections SET status = 'needs_review' WHERE status = 'merged'")
    op.drop_index("ix_scan_detections_merged_into_id", table_name="scan_detections")
    op.drop_column("scan_detections", "merged_into_id")
    op.drop_column("scan_detections", "image_hash")
