"""add role_table_access

Which tables each role may use on each connection. No rows are created here:
after this migration, users who are not superusers can use no tables until an
administrator grants them.

Revision ID: a7d5e2c81f36
Revises: e3f7a91c2d40
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "a7d5e2c81f36"
down_revision = "e3f7a91c2d40"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "role_table_access",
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
            "role_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("roles.id", ondelete="CASCADE"),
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "role_id",
            "connection_id",
            "schema_name",
            "table_name",
            name="uq_role_table_access_role_connection_table",
        ),
    )
    op.create_index(
        op.f("ix_role_table_access_connection_id"),
        "role_table_access",
        ["connection_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_role_table_access_connection_id"), table_name="role_table_access")
    op.drop_table("role_table_access")
