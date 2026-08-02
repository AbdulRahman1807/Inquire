"""create database connections

Revision ID: c5ef1312b9ba
Revises: 298119acdc77
Create Date: 2026-07-31 17:03:50.040812

"""
import uuid
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'c5ef1312b9ba'
down_revision: Union[str, Sequence[str], None] = '298119acdc77'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


NEW_PERMISSIONS = [
    ("connections:read", "View database connections and their schema"),
    ("connections:write", "Create, update, or delete database connections"),
    ("connections:test", "Test connectivity for a database connection"),
]


def upgrade() -> None:
    """Upgrade schema."""
    # Passing these Enum columns to create_table below is enough --
    # SQLAlchemy creates the associated Postgres enum types automatically
    # as part of table creation, so they must NOT also be created here.
    database_dialect = postgresql.ENUM(
        "postgresql", "mysql", "mssql", "oracle", name="database_dialect"
    )
    connection_status = postgresql.ENUM(
        "untested", "connected", "failed", name="connection_status"
    )

    op.create_table(
        "database_connections",
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("dialect", database_dialect, nullable=False),
        sa.Column("host", sa.String(length=255), nullable=False),
        sa.Column("port", sa.Integer(), nullable=False),
        sa.Column("database", sa.String(length=255), nullable=False),
        sa.Column("username", sa.String(length=255), nullable=False),
        sa.Column("encrypted_password", sa.String(), nullable=False),
        sa.Column("ssl_mode", sa.String(length=50), nullable=True),
        sa.Column(
            "status",
            connection_status,
            server_default="untested",
            nullable=False,
        ),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=1000), nullable=True),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_database_connections_name"), "database_connections", ["name"], unique=True
    )
    op.create_index(
        op.f("ix_database_connections_owner_id"), "database_connections", ["owner_id"], unique=False
    )

    # ------------------------------------------------------------------
    # Seed the new permission codes this phase's endpoints enforce, and
    # grant them to the existing "admin" system role (if seeded).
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
    """Downgrade schema."""
    op.drop_index(op.f("ix_database_connections_owner_id"), table_name="database_connections")
    op.drop_index(op.f("ix_database_connections_name"), table_name="database_connections")
    op.drop_table("database_connections")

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

    postgresql.ENUM(name="connection_status").drop(bind, checkfirst=True)
    postgresql.ENUM(name="database_dialect").drop(bind, checkfirst=True)
