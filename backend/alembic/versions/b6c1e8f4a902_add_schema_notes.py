"""add schema_notes

What administrators write about tables, columns and business terms, so the
model does not have to guess from names alone.

Revision ID: b6c1e8f4a902
Revises: a7d5e2c81f36
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "b6c1e8f4a902"
down_revision = "a7d5e2c81f36"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "schema_notes",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "connection_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("database_connections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("schema_name", sa.String(length=255), nullable=False),
        sa.Column("table_name", sa.String(length=255), nullable=False),
        sa.Column("column_name", sa.String(length=255), nullable=False),
        sa.Column("term", sa.String(length=255), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        # Also serves lookups by connection, its first column.
        sa.UniqueConstraint(
            "connection_id",
            "schema_name",
            "table_name",
            "column_name",
            "term",
            name="uq_schema_notes_connection_subject",
        ),
    )


def downgrade() -> None:
    op.drop_table("schema_notes")
