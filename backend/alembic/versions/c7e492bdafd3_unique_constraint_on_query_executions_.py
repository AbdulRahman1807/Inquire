"""unique constraint on query_executions message_id

Closes a TOCTOU race in the AI chat confirm flow: confirming a message
checks "has this already been executed?" then inserts a PENDING execution
record for it as two separate steps, so two concurrent confirm requests for
the same message could both pass the check before either insert lands. A
DB-level unique constraint on message_id makes the second insert fail
instead of silently double-executing a DELETE/UPDATE/DDL -- see the
IntegrityError handling in ExecutionService.execute_sql.

Revision ID: c7e492bdafd3
Revises: b3288f8cf627
Create Date: 2026-08-01 11:26:00.660672

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c7e492bdafd3'
down_revision: Union[str, Sequence[str], None] = 'b3288f8cf627'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Defensively collapse any pre-existing duplicate non-null message_id
    # rows before adding the constraint -- there shouldn't be any in
    # practice, but if the race this migration closes already happened in
    # production, null out message_id on every row but the earliest so the
    # constraint can be added without losing any execution history.
    op.execute(
        """
        UPDATE query_executions
        SET message_id = NULL
        WHERE id IN (
            SELECT id FROM (
                SELECT id, row_number() OVER (
                    PARTITION BY message_id ORDER BY started_at
                ) AS rn
                FROM query_executions
                WHERE message_id IS NOT NULL
            ) ranked
            WHERE rn > 1
        )
        """
    )
    op.drop_index("ix_query_executions_message_id", table_name="query_executions")
    op.create_unique_constraint(
        "uq_query_executions_message_id", "query_executions", ["message_id"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_query_executions_message_id", "query_executions", type_="unique")
    op.create_index(
        "ix_query_executions_message_id", "query_executions", ["message_id"], unique=False
    )
