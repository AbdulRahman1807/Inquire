"""
app/runtime/models.py

Internal dataclasses used within the SQL Runtime subsystem.

These are NOT ORM models and NOT Pydantic schemas.
They are plain Python dataclasses that pass data between
classifier → validator → executor → formatter without any framework coupling.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RawExecutionResult:
    """
    The raw, unformatted output of SQLExecutor.execute().

    Passed directly to ResultFormatter — the formatter knows nothing about
    SQL, statement types, or permissions. It only sees this struct.
    """

    columns: list[str]
    """Ordered list of column names returned by the query."""

    rows: list[dict]
    """
    Each row as a dict keyed by column name.
    All values have been serialized to JSON-safe types by the executor.
    """

    rows_affected: int
    """
    Number of rows affected (for DML) or returned (for SELECT).
    For DDL, this is typically 0.
    """

    execution_time_ms: float
    """Wall-clock time from statement dispatch to result receipt, in milliseconds."""

    truncated: bool = False
    """
    True if the result was capped at max_execution_rows.
    The API response will surface this flag so callers know they did not
    receive the full result set.
    """


@dataclass(frozen=True)
class ExplainResult:
    """
    The output of SQLExecutor.explain().
    Carries the raw execution plan rows.
    """

    plan_rows: list[dict]
    """Raw EXPLAIN (ANALYZE) output rows from the database."""

    execution_time_ms: float
    """Wall-clock time for the EXPLAIN query itself."""


@dataclass(frozen=True)
class PreviewResult:
    """
    The output of SQLExecutor.preview() — what a write *would* do.

    Three distinct outcomes, and callers must tell them apart:

      ran, counted      rows_affected is an int; error and
                        unavailable_reason are both None.
      ran, would fail   error is set. This is useful information, not a
                        failure of the preview: the caller learns the
                        statement is broken before confirming it.
      not attempted     unavailable_reason is set. The preview was skipped
                        for safety (see SQLExecutor.preview), and the
                        absence of a number must not be read as "zero rows".
    """

    rows_affected: int | None = None
    target_table: str | None = None
    execution_time_ms: float | None = None
    error: str | None = None
    unavailable_reason: str | None = None

    @property
    def counted(self) -> bool:
        """True only when a real row count was obtained."""
        return self.rows_affected is not None


@dataclass
class ValidationResult:
    """
    Structured output of SQLValidator.validate().
    """

    is_valid: bool
    errors: list[str] = field(default_factory=list)
    statement_type: str = "UNKNOWN"
    """StatementType value as string — avoids circular imports in tests."""
