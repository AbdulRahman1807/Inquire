"""
app/repositories/execution_confirmation_repository.py

Data access for ExecutionConfirmation challenges.

No business logic — the service layer decides when a challenge is issued and
what a consumed token has to match. This layer only guarantees that
*consuming* one is atomic.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from app.models.execution_confirmation import ExecutionConfirmation


class ExecutionConfirmationRepository:
    """Repository for ExecutionConfirmation. Data access only."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, confirmation: ExecutionConfirmation) -> ExecutionConfirmation:
        self.db.add(confirmation)
        self.db.commit()
        self.db.refresh(confirmation)
        return confirmation

    def consume(self, token_hash: str, *, now: datetime) -> ExecutionConfirmation | None:
        """
        Atomically mark the matching token as spent and return its row.

        This is a single conditional UPDATE ... RETURNING rather than a read
        followed by a write, because "is it still unspent?" and "spend it"
        must not be separable: two concurrent requests carrying the same
        token would otherwise both pass the read and both execute. Postgres
        evaluates the WHERE and the SET in one statement, so exactly one of
        them updates a row and the other gets None.

        Returns None if the token doesn't exist, has already been consumed,
        or has expired. The caller still has to verify what the token is
        *bound to* -- see ExecutionService._consume_confirmation.
        """
        statement = (
            update(ExecutionConfirmation)
            .where(
                ExecutionConfirmation.token_hash == token_hash,
                ExecutionConfirmation.consumed_at.is_(None),
                ExecutionConfirmation.expires_at > now,
            )
            .values(consumed_at=now)
            .returning(ExecutionConfirmation)
            .execution_options(synchronize_session=False)
        )
        row = self.db.execute(statement).scalars().one_or_none()
        self.db.commit()
        return row

    def get_by_token_hash(self, token_hash: str) -> ExecutionConfirmation | None:
        """Read a challenge without consuming it. Diagnostics/tests only."""
        return self.db.query(ExecutionConfirmation).filter_by(token_hash=token_hash).one_or_none()

    def purge_expired(self, *, now: datetime) -> int:
        """
        Delete challenges that can no longer be used.

        Housekeeping only: an expired or consumed row is already inert, since
        consume() filters on both. The durable record of what was challenged
        and by whom lives in AuditLog, so deleting these loses nothing.
        """
        result = self.db.execute(
            delete(ExecutionConfirmation).where(ExecutionConfirmation.expires_at <= now)
        )
        self.db.commit()
        return result.rowcount or 0

    def list_outstanding_for_user(self, user_id: UUID, *, now: datetime) -> list[ExecutionConfirmation]:
        """Unspent, unexpired challenges for a user. Diagnostics/tests only."""
        return (
            self.db.query(ExecutionConfirmation)
            .filter(
                ExecutionConfirmation.requested_by_id == user_id,
                ExecutionConfirmation.consumed_at.is_(None),
                ExecutionConfirmation.expires_at > now,
            )
            .all()
        )
