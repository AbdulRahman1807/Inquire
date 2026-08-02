"""
app/repositories/query_execution_repository.py

Data access layer for QueryExecution records.

No business logic here — only SQL/ORM operations.
The service layer owns all decisions about when and how to create/update records.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.query_execution import ExecutionStatus, QueryExecution, StatementTypeDB


class QueryExecutionRepository:
    """Repository for QueryExecution. No business logic — data access only."""

    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # Write operations
    # ------------------------------------------------------------------

    def create(self, execution: QueryExecution) -> QueryExecution:
        """
        Persist a new QueryExecution record and return the refreshed instance.

        Raises:
            IntegrityError: propagated as-is (e.g. a duplicate message_id --
                see the unique constraint note on QueryExecution.message_id).
                The session is rolled back first so it stays usable for the
                caller; a failed commit otherwise leaves the transaction
                aborted and every subsequent query on this session errors.
        """
        self.db.add(execution)
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            raise
        self.db.refresh(execution)
        return execution

    def update_completed(
        self,
        execution: QueryExecution,
        *,
        status: ExecutionStatus,
        finished_at: datetime,
        duration_ms: float,
        row_count: int | None = None,
        error_message: str | None = None,
    ) -> QueryExecution:
        """
        Update an existing PENDING execution record with its final outcome.

        Called once per execution, after the executor returns or raises.
        """
        execution.status = status
        execution.finished_at = finished_at
        execution.duration_ms = duration_ms
        execution.row_count = row_count
        execution.error_message = error_message
        self.db.commit()
        self.db.refresh(execution)
        return execution

    # ------------------------------------------------------------------
    # Read operations
    # ------------------------------------------------------------------

    def get_by_id(self, execution_id: UUID) -> QueryExecution | None:
        """Fetch a single execution record by primary key."""
        return self.db.get(QueryExecution, execution_id)

    def get_latest_by_message_id(self, message_id: UUID) -> QueryExecution | None:
        """
        The most recent execution (if any) tied to a specific chat message.

        Used as the double-execution guard on the confirm endpoint: if this
        returns a row, that message's SQL has already been executed once.
        """
        stmt = (
            select(QueryExecution)
            .where(QueryExecution.message_id == message_id)
            .order_by(QueryExecution.started_at.desc())
            .limit(1)
        )
        return self.db.scalar(stmt)

    def list_by_connection(
        self,
        connection_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[QueryExecution], int]:
        """
        Return paginated execution history for a specific database connection.

        Returns a (items, total_count) tuple.
        """
        base = select(QueryExecution).where(
            QueryExecution.connection_id == connection_id
        )
        total = self.db.scalar(
            select(func.count()).select_from(base.subquery())
        ) or 0
        items = list(
            self.db.scalars(
                base.order_by(QueryExecution.started_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        return items, total

    def list_by_user(
        self,
        user_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[QueryExecution], int]:
        """
        Return paginated execution history for a specific user.

        Returns a (items, total_count) tuple.
        """
        base = select(QueryExecution).where(
            QueryExecution.executed_by_id == user_id
        )
        total = self.db.scalar(
            select(func.count()).select_from(base.subquery())
        ) or 0
        items = list(
            self.db.scalars(
                base.order_by(QueryExecution.started_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        return items, total

    def list_by_statement_type(
        self,
        statement_type: StatementTypeDB,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[QueryExecution], int]:
        """Filter history by statement type (useful for audit dashboards)."""
        base = select(QueryExecution).where(
            QueryExecution.statement_type == statement_type
        )
        total = self.db.scalar(
            select(func.count()).select_from(base.subquery())
        ) or 0
        items = list(
            self.db.scalars(
                base.order_by(QueryExecution.started_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        return items, total
