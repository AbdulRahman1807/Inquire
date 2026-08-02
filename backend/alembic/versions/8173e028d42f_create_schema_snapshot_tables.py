"""create schema snapshot tables

Revision ID: 8173e028d42f
Revises: c5ef1312b9ba
Create Date: 2026-07-31 18:08:17.296138

"""
import uuid
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '8173e028d42f'
down_revision: Union[str, Sequence[str], None] = 'c5ef1312b9ba'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


NEW_PERMISSIONS = [
    ("connections:refresh", "Discover and persist a new schema snapshot for a database connection"),
]


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "schema_snapshots",
        sa.Column("connection_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("schema_hash", sa.String(length=64), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["connection_id"], ["database_connections.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("connection_id", "version", name="uq_schema_snapshots_connection_version"),
    )
    op.create_index(
        op.f("ix_schema_snapshots_connection_id"), "schema_snapshots", ["connection_id"], unique=False
    )

    op.create_table(
        "database_schemas",
        sa.Column("snapshot_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["snapshot_id"], ["schema_snapshots.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_database_schemas_snapshot_id"), "database_schemas", ["snapshot_id"], unique=False
    )

    op.create_table(
        "database_tables",
        sa.Column("schema_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["schema_id"], ["database_schemas.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_database_tables_schema_id"), "database_tables", ["schema_id"], unique=False
    )

    op.create_table(
        "database_columns",
        sa.Column("table_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("type", sa.String(length=255), nullable=False),
        sa.Column("nullable", sa.Boolean(), nullable=False),
        sa.Column("default", sa.String(length=1000), nullable=True),
        sa.Column("is_primary_key", sa.Boolean(), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["table_id"], ["database_tables.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_database_columns_table_id"), "database_columns", ["table_id"], unique=False
    )

    op.create_table(
        "database_foreign_keys",
        sa.Column("table_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("constrained_columns", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("referred_schema", sa.String(length=255), nullable=True),
        sa.Column("referred_table", sa.String(length=255), nullable=False),
        sa.Column("referred_columns", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["table_id"], ["database_tables.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_database_foreign_keys_table_id"), "database_foreign_keys", ["table_id"], unique=False
    )

    op.create_table(
        "database_indexes",
        sa.Column("table_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=True),
        sa.Column("columns", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("unique", sa.Boolean(), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["table_id"], ["database_tables.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_database_indexes_table_id"), "database_indexes", ["table_id"], unique=False
    )

    op.create_table(
        "database_views",
        sa.Column("schema_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["schema_id"], ["database_schemas.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_database_views_schema_id"), "database_views", ["schema_id"], unique=False
    )

    # ------------------------------------------------------------------
    # Seed the new permission this phase's refresh endpoint enforces, and
    # grant it to the existing "admin" system role (if seeded).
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
    op.drop_index(op.f("ix_database_views_schema_id"), table_name="database_views")
    op.drop_table("database_views")
    op.drop_index(op.f("ix_database_indexes_table_id"), table_name="database_indexes")
    op.drop_table("database_indexes")
    op.drop_index(op.f("ix_database_foreign_keys_table_id"), table_name="database_foreign_keys")
    op.drop_table("database_foreign_keys")
    op.drop_index(op.f("ix_database_columns_table_id"), table_name="database_columns")
    op.drop_table("database_columns")
    op.drop_index(op.f("ix_database_tables_schema_id"), table_name="database_tables")
    op.drop_table("database_tables")
    op.drop_index(op.f("ix_database_schemas_snapshot_id"), table_name="database_schemas")
    op.drop_table("database_schemas")
    op.drop_index(op.f("ix_schema_snapshots_connection_id"), table_name="schema_snapshots")
    op.drop_table("schema_snapshots")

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
