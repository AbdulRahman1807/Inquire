"""add query executions table

Revision ID: a3f92c8d1b05
Revises: 06afcf1a2eb3
Create Date: 2026-07-31 20:30:00.000000

Creates the ``query_executions`` table for the SQL Runtime subsystem.

This migration:
  - Creates two new PostgreSQL native enum types:
      statement_type_enum  (SELECT, INSERT, UPDATE, DELETE, DDL, UNKNOWN)
      execution_status_enum (pending, success, error, timeout)
  - Creates the query_executions table with FKs to:
      database_connections (SET NULL on delete)
      users               (SET NULL on delete)

FKs are SET NULL (not CASCADE) so that execution history is preserved
even after a connection or user is deleted — important for audit purposes.
"""

import uuid
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a3f92c8d1b05"
down_revision: Union[str, None] = "06afcf1a2eb3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


NEW_PERMISSIONS = [
    ("execution:execute", "Execute a validated SQL statement against a database connection"),
    ("execution:explain", "Run EXPLAIN [ANALYZE] on a SQL statement"),
    ("execution:history", "View execution history for a database connection"),
    ("execution:read", "View a single query execution record"),
]


def upgrade() -> None:
    # ------------------------------------------------------------------
    # Enum types
    # ------------------------------------------------------------------
    # Passing these Enum columns to create_table below is enough --
    # SQLAlchemy creates the associated Postgres enum types automatically
    # as part of table creation, so they must NOT also be created here.
    statement_type_enum = postgresql.ENUM(
        "SELECT",
        "INSERT",
        "UPDATE",
        "DELETE",
        "DDL",
        "UNKNOWN",
        name="statement_type_enum",
    )

    execution_status_enum = postgresql.ENUM(
        "pending",
        "success",
        "error",
        "timeout",
        name="execution_status_enum",
    )

    # ------------------------------------------------------------------
    # Table
    # ------------------------------------------------------------------
    op.create_table(
        "query_executions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        # Foreign keys — SET NULL so history survives deletions
        sa.Column(
            "connection_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("database_connections.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
        sa.Column(
            "executed_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
        # SQL content
        sa.Column("sql", sa.Text, nullable=False),
        sa.Column(
            "statement_type",
            statement_type_enum,
            nullable=False,
            server_default="UNKNOWN",
        ),
        # Status & timing
        sa.Column(
            "status",
            execution_status_enum,
            nullable=False,
            server_default="pending",
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Float, nullable=True),
        # Result metadata
        sa.Column("row_count", sa.Integer, nullable=True),
        sa.Column("error_message", sa.String(2000), nullable=True),
        # Target database context
        sa.Column("db_dialect", sa.String(50), nullable=True),
        sa.Column("client_ip", sa.String(45), nullable=True),
    )

    # Additional index for common query patterns
    op.create_index(
        "ix_query_executions_started_at",
        "query_executions",
        ["started_at"],
    )
    op.create_index(
        "ix_query_executions_status",
        "query_executions",
        ["status"],
    )

    # ------------------------------------------------------------------
    # Seed the new permissions this phase's endpoints enforce, and grant
    # them to the existing "admin" system role (if seeded).
    # ------------------------------------------------------------------
    permissions_table = sa.table(
        "permissions",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("description", sa.String),
    )
    role_permissions_table = sa.table(
        "role_permissions",
        sa.column("role_id", postgresql.UUID(as_uuid=True)),
        sa.column("permission_id", postgresql.UUID(as_uuid=True)),
    )

    permission_ids = {code: uuid.uuid4() for code, _ in NEW_PERMISSIONS}

    op.bulk_insert(
        permissions_table,
        [
            {"id": permission_ids[code], "code": code, "description": description}
            for code, description in NEW_PERMISSIONS
        ],
    )

    bind = op.get_bind()
    admin_role_id = bind.execute(sa.text("SELECT id FROM roles WHERE name = 'admin'")).scalar_one_or_none()

    if admin_role_id is not None:
        op.bulk_insert(
            role_permissions_table,
            [
                {"role_id": admin_role_id, "permission_id": permission_id}
                for permission_id in permission_ids.values()
            ],
        )


def downgrade() -> None:
    op.drop_index("ix_query_executions_status", table_name="query_executions")
    op.drop_index("ix_query_executions_started_at", table_name="query_executions")
    op.drop_table("query_executions")

    # Drop enum types after table is removed
    op.execute("DROP TYPE IF EXISTS execution_status_enum")
    op.execute("DROP TYPE IF EXISTS statement_type_enum")

    bind = op.get_bind()
    bind.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN "
            "(SELECT id FROM permissions WHERE code IN :codes)"
        ).bindparams(sa.bindparam("codes", expanding=True)),
        {"codes": [code for code, _ in NEW_PERMISSIONS]},
    )
    bind.execute(
        sa.text("DELETE FROM permissions WHERE code IN :codes").bindparams(
            sa.bindparam("codes", expanding=True)
        ),
        {"codes": [code for code, _ in NEW_PERMISSIONS]},
    )
