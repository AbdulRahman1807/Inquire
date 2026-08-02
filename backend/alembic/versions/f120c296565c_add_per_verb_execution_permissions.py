"""add per verb execution permissions

Revision ID: f120c296565c
Revises: f1a2b3c4d5e6
Create Date: 2026-08-01 04:44:44.840446

"""
import uuid
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'f120c296565c'
down_revision: Union[str, Sequence[str], None] = 'f1a2b3c4d5e6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Per-verb execution permissions. execution:execute (seeded earlier) is kept
# as a blanket permission that still grants all four -- see
# app/runtime/permissions.py. These are additive, narrower alternatives so a
# role can be scoped to e.g. read-only access.
NEW_PERMISSIONS = [
    ("execution:select", "Execute SELECT statements against a database connection"),
    ("execution:insert", "Execute INSERT statements against a database connection"),
    ("execution:update", "Execute UPDATE statements against a database connection"),
    ("execution:delete", "Execute DELETE statements against a database connection"),
]

# New system roles demonstrating the actual requirement: low-level users get
# read-only access, mid-level users get read/write but not delete, full
# write+delete access stays reserved to admin.
NEW_ROLES = [
    # (name, description, permission codes granted)
    (
        "plant_floor_viewer",
        "Read-only access: can chat and run SELECT queries, cannot write or delete",
        [
            "ai:chat",
            "conversations:read",
            "conversations:write",
            "connections:read",
            "execution:select",
        ],
    ),
    (
        "engineer",
        "Can run read and write queries (SELECT/INSERT/UPDATE), cannot delete",
        [
            "ai:chat",
            "conversations:read",
            "conversations:write",
            "connections:read",
            "execution:select",
            "execution:insert",
            "execution:update",
        ],
    ),
]


def upgrade() -> None:
    """Upgrade schema."""
    permissions_table = sa.table(
        "permissions",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("description", sa.String),
    )
    roles_table = sa.table(
        "roles",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("name", sa.String),
        sa.column("description", sa.String),
        sa.column("is_system", sa.Boolean),
    )
    role_permissions_table = sa.table(
        "role_permissions",
        sa.column("role_id", postgresql.UUID(as_uuid=True)),
        sa.column("permission_id", postgresql.UUID(as_uuid=True)),
    )

    new_permission_ids = {code: uuid.uuid4() for code, _ in NEW_PERMISSIONS}

    op.bulk_insert(
        permissions_table,
        [
            {"id": new_permission_ids[code], "code": code, "description": description}
            for code, description in NEW_PERMISSIONS
        ],
    )

    bind = op.get_bind()

    # Grant the four new permissions to the existing "admin" role, same as
    # every other permission it already has.
    admin_role_id = bind.execute(sa.text("SELECT id FROM roles WHERE name = 'admin'")).scalar_one_or_none()
    if admin_role_id is not None:
        op.bulk_insert(
            role_permissions_table,
            [
                {"role_id": admin_role_id, "permission_id": permission_id}
                for permission_id in new_permission_ids.values()
            ],
        )

    # Look up the ids of every permission the new roles need (some, like
    # ai:chat and connections:read, were seeded in earlier migrations).
    all_needed_codes = sorted({code for _, _, codes in NEW_ROLES for code in codes})
    rows = bind.execute(
        sa.text("SELECT id, code FROM permissions WHERE code IN :codes").bindparams(
            sa.bindparam("codes", expanding=True)
        ),
        {"codes": all_needed_codes},
    ).fetchall()
    permission_id_by_code = {code: permission_id for permission_id, code in rows}

    new_role_ids = {name: uuid.uuid4() for name, _, _ in NEW_ROLES}

    op.bulk_insert(
        roles_table,
        [
            {"id": new_role_ids[name], "name": name, "description": description, "is_system": True}
            for name, description, _ in NEW_ROLES
        ],
    )

    op.bulk_insert(
        role_permissions_table,
        [
            {"role_id": new_role_ids[name], "permission_id": permission_id_by_code[code]}
            for name, _, codes in NEW_ROLES
            for code in codes
        ],
    )


def downgrade() -> None:
    """Downgrade schema."""
    bind = op.get_bind()

    role_names = [name for name, _, _ in NEW_ROLES]
    bind.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE role_id IN "
            "(SELECT id FROM roles WHERE name IN :names)"
        ).bindparams(sa.bindparam("names", expanding=True)),
        {"names": role_names},
    )
    bind.execute(
        sa.text("DELETE FROM roles WHERE name IN :names").bindparams(
            sa.bindparam("names", expanding=True)
        ),
        {"names": role_names},
    )

    new_codes = [code for code, _ in NEW_PERMISSIONS]
    bind.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN "
            "(SELECT id FROM permissions WHERE code IN :codes)"
        ).bindparams(sa.bindparam("codes", expanding=True)),
        {"codes": new_codes},
    )
    bind.execute(
        sa.text("DELETE FROM permissions WHERE code IN :codes").bindparams(
            sa.bindparam("codes", expanding=True)
        ),
        {"codes": new_codes},
    )
