"""
app/models/query_execution.py

ORM model for the SQL Runtime execution history table.

Every query that passes through the runtime pipeline creates one row here —
whether it succeeds, fails, or times out. This record is the authoritative
audit trail for all executed SQL.

Future extensions (client_ip, cancel_token, explain plans) are documented
as TODO columns so the migration path is obvious.
"""

import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, Enum, Float, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import ForeignKey

from app.db.models import ORMBase


class StatementTypeDB(str, enum.Enum):
    """Database-level enum for SQL statement classification."""

    SELECT = "SELECT"
    INSERT = "INSERT"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    DDL = "DDL"
    UNKNOWN = "UNKNOWN"


class ExecutionStatus(str, enum.Enum):
    """Lifecycle status of a query execution record."""

    PENDING = "pending"
    SUCCESS = "success"
    ERROR = "error"
    TIMEOUT = "timeout"


class QueryExecution(ORMBase):
    """
    Persisted record of a SQL execution attempt.

    Covers the full lifecycle: PENDING (written before execution begins),
    then updated to SUCCESS / ERROR / TIMEOUT on completion.

    This table is append-only in intent — existing rows are only updated once
    (to record the outcome). They are never deleted by application logic.
    """

    __tablename__ = "query_executions"

    # ------------------------------------------------------------------
    # Foreign keys — both nullable (SET NULL) so history survives deletions
    # ------------------------------------------------------------------

    connection_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("database_connections.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    executed_by_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # The chat message (if any) whose generated SQL this execution ran.
    # Nullable because the plain runtime API (POST /connections/{id}/execute)
    # can be called directly, with no AI-generated message behind it.
    #
    # unique=True closes a TOCTOU race in the confirm flow: confirming a
    # message checks "has this message already been executed?" and then
    # inserts a PENDING record for it as two separate steps. Two concurrent
    # confirm requests for the same message could both pass the check
    # before either insert lands. The DB-level uniqueness (Postgres allows
    # multiple NULLs under a UNIQUE constraint, so the direct-execute path
    # with no message_id is unaffected) guarantees only one such insert can
    # ever succeed -- the second raises IntegrityError, which the service
    # layer translates into MessageAlreadyExecutedError instead of letting
    # a second DELETE/UPDATE/DDL actually run.
    message_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("messages.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
        index=True,
    )

    # ------------------------------------------------------------------
    # SQL content
    # ------------------------------------------------------------------

    sql: Mapped[str] = mapped_column(Text, nullable=False)
    """The original SQL string as submitted to the runtime."""

    statement_type: Mapped[StatementTypeDB] = mapped_column(
        Enum(
            StatementTypeDB,
            name="statement_type_enum",
            native_enum=True,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=StatementTypeDB.UNKNOWN,
    )

    # ------------------------------------------------------------------
    # Status & timing
    # ------------------------------------------------------------------

    status: Mapped[ExecutionStatus] = mapped_column(
        Enum(
            ExecutionStatus,
            name="execution_status_enum",
            native_enum=True,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=ExecutionStatus.PENDING,
    )

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    """Wall-clock execution time in milliseconds."""

    # ------------------------------------------------------------------
    # Result metadata
    # ------------------------------------------------------------------

    row_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    """Rows returned (SELECT) or affected (DML). Null for failed executions."""

    error_message: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    """Sanitized error message. Never contains raw psycopg tracebacks."""

    # ------------------------------------------------------------------
    # Target database context
    # ------------------------------------------------------------------

    db_dialect: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="SQLAlchemy dialect name (postgresql, mysql, mssql) at execution time.",
    )

    # TODO: Populate client_ip from the HTTP request in a future sprint.
    client_ip: Mapped[str | None] = mapped_column(
        String(45),
        nullable=True,
        comment="IPv4/IPv6 of the API caller. Reserved for future audit enrichment.",
    )

    # ------------------------------------------------------------------
    # Immutable execution snapshot
    # ------------------------------------------------------------------
    # Captured at execution time so the audit trail stays historically
    # accurate even if roles, schema, or prompts change afterwards.

    validation_result: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    """Serialized ValidationResult (is_valid, errors, statement_type) at execution time."""

    permission_snapshot: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    """Sorted list of the caller's granted permission codes at execution time."""
