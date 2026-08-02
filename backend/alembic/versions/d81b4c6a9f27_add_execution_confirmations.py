"""add execution confirmations table

Revision ID: d81b4c6a9f27
Revises: c7e492bdafd3
Create Date: 2026-08-02 14:10:00.000000

Creates ``execution_confirmations``: the single-use challenge that gates
destructive statements submitted to POST /connections/{id}/execute.

Before this, that endpoint validated, permission-checked, and executed in one
call, so a caller holding execution:delete could run a DELETE with no
confirmation step -- the two-tier confirmation was enforced in the UI only.
The chat pipeline was never affected: its message_id already functions as a
confirmation token.

Unlike query_executions, the foreign keys here CASCADE rather than SET NULL.
These rows are ephemeral (minutes) and are not the audit trail -- AuditLog
carries CONFIRMATION_ISSUED / CONFIRMATION_CONSUMED / CONFIRMATION_REJECTED,
and that survives deletion of the user or connection.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "d81b4c6a9f27"
down_revision: Union[str, None] = "c7e492bdafd3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "execution_confirmations",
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
        # Only the hash of the issued token is stored, so a dump of this
        # table cannot be replayed.
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column(
            "connection_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("database_connections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "requested_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # The exact statement the token authorises, plus its hash for the
        # binding check on consume.
        sa.Column("sql", sa.Text, nullable=False),
        sa.Column("sql_hash", sa.String(64), nullable=False),
        sa.Column("statement_type", sa.String(20), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
    )

    # Unique: a token hash identifies exactly one challenge, and the atomic
    # "UPDATE ... WHERE consumed_at IS NULL" in the repository relies on this
    # lookup being singular.
    op.create_index(
        "ix_execution_confirmations_token_hash",
        "execution_confirmations",
        ["token_hash"],
        unique=True,
    )
    op.create_index(
        "ix_execution_confirmations_connection_id",
        "execution_confirmations",
        ["connection_id"],
    )
    op.create_index(
        "ix_execution_confirmations_requested_by_id",
        "execution_confirmations",
        ["requested_by_id"],
    )
    # Supports purging expired challenges.
    op.create_index(
        "ix_execution_confirmations_expires_at",
        "execution_confirmations",
        ["expires_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_execution_confirmations_expires_at", table_name="execution_confirmations"
    )
    op.drop_index(
        "ix_execution_confirmations_requested_by_id", table_name="execution_confirmations"
    )
    op.drop_index(
        "ix_execution_confirmations_connection_id", table_name="execution_confirmations"
    )
    op.drop_index(
        "ix_execution_confirmations_token_hash", table_name="execution_confirmations"
    )
    op.drop_table("execution_confirmations")
