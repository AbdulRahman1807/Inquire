"""
app/schemas/execution.py

Pydantic v2 schemas for the SQL Runtime API.

All request/response shapes for:
  POST /connections/{id}/execute
  POST /connections/{id}/explain
  GET  /connections/{id}/history
  GET  /executions/{id}
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.sql_generation import SQLGenerationResult


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------


class ExecuteRequest(BaseModel):
    """
    Body for POST /connections/{connection_id}/execute.

    The caller (typically the AI Query Engine route) supplies a
    ``SQLGenerationResult`` produced by the AI layer. The runtime never
    generates SQL — it only consumes this contract.
    """

    sql_generation_result: SQLGenerationResult = Field(
        ...,
        description="The SQL to execute, as produced by the AI Query Engine.",
    )

    message_id: UUID | None = Field(
        default=None,
        description=(
            "The chat Message whose generated SQL this executes, if any. "
            "Set by the chat/confirm flow; left null for direct runtime API calls."
        ),
    )

    granted_permissions: set[str] = Field(
        default_factory=set,
        description=(
            "The resolved permission codes for the calling user "
            "(e.g. {'execution:execute'}). "
            "Supplied by the route layer after RBAC resolution."
        ),
    )

    limit: int | None = Field(
        default=None,
        ge=1,
        le=10_000,
        description="Maximum rows to return. Capped at settings.max_execution_rows.",
    )

    offset: int | None = Field(
        default=None,
        ge=0,
        description="Number of rows to skip (pagination).",
    )

    timeout_seconds: int | None = Field(
        default=None,
        ge=1,
        le=300,
        description=(
            "Per-request timeout override in seconds. "
            "Falls back to settings.execution_timeout_seconds when None."
        ),
    )

    confirmation_token: str | None = Field(
        default=None,
        description=(
            "Confirmation token authorising a destructive statement "
            "(INSERT/UPDATE/DELETE/DDL). Leave null on the first call: the "
            "response comes back with status='confirmation_required' and a "
            "token in `confirmation`. Resubmit the identical request with "
            "that token to execute. Tokens are single-use, expire, and are "
            "bound to the exact SQL, caller, and connection they were issued "
            "for. Ignored for SELECT, which never needs confirmation."
        ),
    )

    cancel_token: str | None = Field(
        default=None,
        description=(
            "Opaque cancellation token. "
            "# TODO: implement query cancellation via this token in a future sprint."
        ),
    )


class ExplainRequest(BaseModel):
    """
    Body for POST /connections/{connection_id}/explain.
    """

    sql_generation_result: SQLGenerationResult

    granted_permissions: set[str] = Field(default_factory=set)

    analyze: bool = Field(
        default=False,
        description=(
            "If True, runs EXPLAIN ANALYZE (actually executes the query, read-only)."
        ),
    )

    timeout_seconds: int | None = Field(default=None, ge=1, le=300)

    cancel_token: str | None = Field(
        default=None,
        description="# TODO: implement cancellation.",
    )


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------


class WritePreview(BaseModel):
    """
    What a write would do, measured by running it and rolling it back.

    This is the part of the confirmation step a non-technical user can
    actually act on. Showing someone the SQL asks them to approve something
    they were hired not to be able to read; showing them "1,247 rows in
    production_orders" asks them a question about their own job.

    Exactly one of `rows_affected`, `error`, `unavailable_reason` is
    meaningful. A null `rows_affected` never means "zero rows" -- check
    `counted` first.
    """

    counted: bool = Field(
        description="True only when a real row count was obtained from the database."
    )
    rows_affected: int | None = Field(
        default=None,
        description="Rows the statement would change. Null unless `counted` is true.",
    )
    target_table: str | None = Field(
        default=None,
        description="Best-effort name of the table being written to. Display only.",
    )
    error: str | None = Field(
        default=None,
        description=(
            "Set when the statement was run but the database rejected it. The "
            "statement would fail on execute too -- this surfaces it before "
            "anyone confirms it."
        ),
    )
    unavailable_reason: str | None = Field(
        default=None,
        description="Set when no preview was attempted, explaining why.",
    )
    summary: str = Field(
        description="One-line plain-English rendering of the above, safe to show as-is."
    )


class ConfirmationChallenge(BaseModel):
    """
    The server's answer to "you asked me to run something destructive."

    Returned instead of executing, when a non-SELECT statement arrives at
    /execute without a valid token. Resubmit the identical request with
    `token` set to execute it.
    """

    token: str = Field(description="Single-use token. Shown once; not recoverable.")
    statement_type: str = Field(description="What the statement was classified as.")
    expires_at: datetime = Field(description="After this, the token is inert.")
    message: str = Field(description="Human-readable summary of what needs confirming.")
    preview: WritePreview | None = Field(
        default=None,
        description="What the statement would change, if a preview could be taken.",
    )


class ExecutionResponse(BaseModel):
    """
    Standardised response for both /execute and /explain endpoints.

    Shape::

        {
          "success": true,
          "status": "executed",
          "execution_time_ms": 43.2,
          "rows_affected": 10,
          "columns": ["id", "name"],
          "rows": [{"id": 1, "name": "Alice"}, ...],
          "truncated": false,
          "error": null,
          "explain_plan": null,
          "confirmation": null
        }

    When a destructive statement needs confirming, `status` is
    "confirmation_required", `success` is false (nothing ran), and
    `confirmation` carries the challenge.
    """

    success: bool

    status: Literal["executed", "confirmation_required"] = Field(
        default="executed",
        description=(
            "Whether the statement ran or is waiting on confirmation. "
            "`success` describes the outcome of an execution that happened; "
            "read this field to tell 'it failed' from 'it hasn't run yet'."
        ),
    )

    confirmation: ConfirmationChallenge | None = Field(
        default=None,
        description="Set only when status == 'confirmation_required'.",
    )
    execution_id: UUID | None = Field(
        default=None,
        description="The persisted QueryExecution id. Null for /explain (not persisted).",
    )
    execution_time_ms: float | None = None
    rows_affected: int = 0
    columns: list[str] = Field(default_factory=list)
    rows: list[dict] = Field(default_factory=list)
    truncated: bool = False
    error: str | None = None
    explain_plan: list[dict] | None = None


# ---------------------------------------------------------------------------
# History / audit schemas
# ---------------------------------------------------------------------------


class QueryExecutionRead(BaseModel):
    """
    Read schema for a single ``QueryExecution`` history record.
    """

    model_config = {"from_attributes": True}

    id: UUID
    connection_id: UUID | None
    executed_by_id: UUID | None
    message_id: UUID | None
    sql: str
    statement_type: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    duration_ms: float | None
    row_count: int | None
    error_message: str | None
    db_dialect: str | None
    validation_result: dict
    permission_snapshot: list[str]
    created_at: datetime


class QueryExecutionListResponse(BaseModel):
    """Paginated list of execution history records."""

    total: int
    limit: int
    offset: int
    items: list[QueryExecutionRead]
