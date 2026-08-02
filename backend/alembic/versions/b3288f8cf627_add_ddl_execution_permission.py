"""add ddl execution permission

Revision ID: b3288f8cf627
Revises: 3a24ea9c369c
Create Date: 2026-08-01 10:34:34.929550

"""
import uuid
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'b3288f8cf627'
down_revision: Union[str, Sequence[str], None] = '3a24ea9c369c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# DDL is its own permission, separate from execution:select/insert/update/
# delete -- a role granted DML access does not get schema-mutating access
# for free. Only admin (via this explicit grant, and independently via the
# blanket execution:execute bypass) gets it.
NEW_PERMISSIONS = [
    ("execution:ddl", "Execute DDL statements (CREATE, ALTER, DROP, TRUNCATE, GRANT, REVOKE) against a database connection"),
]


def upgrade() -> None:
    """Upgrade schema."""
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
    bind = op.get_bind()
    codes = [code for code, _ in NEW_PERMISSIONS]

    bind.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN "
            "(SELECT id FROM permissions WHERE code IN :codes)"
        ).bindparams(sa.bindparam("codes", expanding=True)),
        {"codes": codes},
    )
    bind.execute(
        sa.text("DELETE FROM permissions WHERE code IN :codes").bindparams(
            sa.bindparam("codes", expanding=True)
        ),
        {"codes": codes},
    )
