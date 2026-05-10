"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2025-01-01 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "work_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("component_id", sa.String(128), nullable=False, index=True),
        sa.Column(
            "component_type",
            sa.Enum("API", "MCP_HOST", "DISTRIBUTED_CACHE", "ASYNC_QUEUE", "RDBMS", "NOSQL", name="componenttype"),
            nullable=False,
        ),
        sa.Column(
            "severity",
            sa.Enum("P0", "P1", "P2", "P3", name="severity"),
            nullable=False,
        ),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column(
            "status",
            sa.Enum("OPEN", "INVESTIGATING", "RESOLVED", "CLOSED", name="workitemstatus"),
            nullable=False,
            server_default="OPEN",
        ),
        sa.Column("signal_count", sa.Integer(), server_default="1"),
        sa.Column("assigned_to", sa.String(256), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("mttr_seconds", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "rcas",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "work_item_id",
            sa.String(36),
            sa.ForeignKey("work_items.id", ondelete="CASCADE"),
            unique=True,
            nullable=False,
        ),
        sa.Column("incident_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("incident_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("root_cause_category", sa.String(64), nullable=False),
        sa.Column("root_cause_description", sa.Text(), nullable=False),
        sa.Column("fix_applied", sa.Text(), nullable=False),
        sa.Column("prevention_steps", sa.Text(), nullable=False),
        sa.Column("submitted_by", sa.String(256), server_default="operator"),
        sa.Column("submitted_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("mttr_seconds", sa.Float(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("rcas")
    op.drop_table("work_items")
    op.execute("DROP TYPE IF EXISTS workitemstatus")
    op.execute("DROP TYPE IF EXISTS severity")
    op.execute("DROP TYPE IF EXISTS componenttype")
