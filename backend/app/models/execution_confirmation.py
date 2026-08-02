"""
app/models/execution_confirmation.py

A server-issued, single-use challenge authorising exactly one destructive
statement.

Why this exists
---------------
The chat pipeline already has a real two-step confirmation: POST /ai/chat
returns ``confirmation_required`` plus a message_id, the SQL is persisted,
and POST /ai/chat/{message_id}/confirm re-fetches that persisted SQL and
runs it. The message_id *is* a confirmation token in every meaningful sense
-- server-issued, bound to exact SQL, bound to whoever owns the
conversation, and single-use via the unique constraint on
QueryExecution.message_id.

The raw runtime endpoint (POST /connections/{id}/execute) had no equivalent.
It validated, permission-checked, and executed in one shot, so a caller with
execution:delete could issue a DELETE with no confirmation step at all --
which made "every destructive action requires an explicit confirmation" true
of the UI and false of the API. This table is the raw path's equivalent of a
message_id.

What the token is bound to
--------------------------
A token authorises one statement and nothing else. Consuming it requires
matching all of:

    requested_by_id   -- can't be handed to another user
    connection_id     -- can't be replayed against a different database
    sql_hash          -- can't be swapped for a broader statement
                         (get a token for `DELETE ... WHERE id = 1`,
                         use it for `DELETE FROM ...`)
    statement_type    -- redundant given sql_hash, recorded for audit
    consumed_at IS NULL, expires_at > now

Only the *hash* of the token is stored. The token itself is returned to the
caller once and never persisted, so a dump of this table can't be replayed
-- the same reasoning as storing password hashes.

These rows are ephemeral (minutes), not audit records. The durable trail
lives in AuditLog (CONFIRMATION_ISSUED / CONFIRMATION_CONSUMED) and
QueryExecution, so the foreign keys here CASCADE rather than SET NULL.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models import ORMBase


class ExecutionConfirmation(ORMBase):
    """One outstanding confirmation challenge."""

    __tablename__ = "execution_confirmations"

    #: SHA-256 of the opaque token handed to the caller. The token itself is
    #: never stored -- see the module docstring.
    token_hash: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        index=True,
        nullable=False,
    )

    connection_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("database_connections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    requested_by_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    #: The exact statement this token authorises. Kept in full (not just the
    #: hash) so an auditor can read what was challenged without reconstructing
    #: it from another table.
    sql: Mapped[str] = mapped_column(Text, nullable=False)

    #: SHA-256 of `sql`, compared on consume. Binding is to the exact string:
    #: a caller must resubmit byte-identical SQL, which is the point.
    sql_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    statement_type: Mapped[str] = mapped_column(String(20), nullable=False)

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )

    #: Set atomically at consume time. A non-null value means this token has
    #: already been spent and can never be used again.
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
