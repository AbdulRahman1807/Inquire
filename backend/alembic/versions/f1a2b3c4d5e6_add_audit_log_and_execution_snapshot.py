"""add audit log and execution snapshot

Revision ID: f1a2b3c4d5e6
Revises: a3f92c8d1b05
Create Date: 2026-07-31 22:00:00.000000

Phase 6 -- End-to-End Query Orchestration.

This migration:
  - Creates the `audit_logs` table: the cross-cutting audit trail for the
    whole chat -> generate -> validate -> execute pipeline (not just the
    execution step that `query_executions` already covers).
  - Adds `message_id`, `validation_result`, and `permission_snapshot` to
    `query_executions`:
      * `message_id` links an execution back to the chat Message whose
        generated SQL it ran (nullable -- the plain runtime API can be
        called directly with no AI-generated message behind it).
      * `validation_result` / `permission_snapshot` are an immutable
        snapshot captured at execution time, so the audit trail stays
        historically accurate even if roles or validation rules change
        later.

No new permission codes are needed -- the chat/confirm flow reuses the
existing `ai:chat` (route gate) and `execution:execute` (internal
RuntimePermissionChecker gate) permissions.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, None] = "a3f92c8d1b05"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # audit_logs
    # ------------------------------------------------------------------
    op.create_table(
        "audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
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
        sa.Column("event_type", sa.String(length=100), nullable=False),
        sa.Column(
            "actor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("event_metadata", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_audit_logs_event_type"), "audit_logs", ["event_type"], unique=False)
    op.create_index(op.f("ix_audit_logs_actor_id"), "audit_logs", ["actor_id"], unique=False)
    op.create_index(op.f("ix_audit_logs_resource_id"), "audit_logs", ["resource_id"], unique=False)

    # ------------------------------------------------------------------
    # query_executions: message linkage + immutable snapshot
    # ------------------------------------------------------------------
    op.add_column(
        "query_executions",
        sa.Column(
            "message_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index(
        op.f("ix_query_executions_message_id"), "query_executions", ["message_id"], unique=False
    )
    op.add_column(
        "query_executions",
        sa.Column("validation_result", postgresql.JSONB(), nullable=False, server_default="{}"),
    )
    op.add_column(
        "query_executions",
        sa.Column("permission_snapshot", postgresql.JSONB(), nullable=False, server_default="[]"),
    )


def downgrade() -> None:
    op.drop_column("query_executions", "permission_snapshot")
    op.drop_column("query_executions", "validation_result")
    op.drop_index(op.f("ix_query_executions_message_id"), table_name="query_executions")
    op.drop_column("query_executions", "message_id")

    op.drop_index(op.f("ix_audit_logs_resource_id"), table_name="audit_logs")
    op.drop_index(op.f("ix_audit_logs_actor_id"), table_name="audit_logs")
    op.drop_index(op.f("ix_audit_logs_event_type"), table_name="audit_logs")
    op.drop_table("audit_logs")
