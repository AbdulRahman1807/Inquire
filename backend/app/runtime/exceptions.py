"""
app/runtime/exceptions.py

All domain-level exceptions raised by the SQL Runtime subsystem.

These are framework-agnostic — no HTTPException here. The API route layer
translates them into the appropriate HTTP status codes.
"""


class SQLRuntimeError(Exception):
    """Base class for all SQL Runtime exceptions."""


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


class SQLValidationError(SQLRuntimeError):
    """
    Raised when the submitted SQL fails validation.

    Carries a list of human-readable error messages that are safe to surface
    to the API caller.
    """

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors))


# ---------------------------------------------------------------------------
# Permissions
# ---------------------------------------------------------------------------


class InsufficientRuntimePermissionsError(SQLRuntimeError):
    """
    Raised when the caller's granted permission set does not include the
    permission required for the requested statement type.

    This is a runtime-level check; RBAC enforcement happens upstream at the
    route layer. This class is intentionally decoupled from RBAC internals.
    """

    def __init__(self, required: str, granted: set[str]) -> None:
        self.required = required
        self.granted = granted
        super().__init__(
            f"Permission '{required}' is required but not in granted set: {sorted(granted)}"
        )


# ---------------------------------------------------------------------------
# Confirmation
# ---------------------------------------------------------------------------


class ConfirmationTokenError(SQLRuntimeError):
    """
    Raised when a confirmation token is present but cannot authorise the
    statement it was submitted with.

    Covers every failure mode of a token: unknown, already consumed, expired,
    or bound to a different user / connection / statement. The message is
    deliberately the same shape for all of them -- distinguishing "expired"
    from "not yours" would tell a caller probing tokens which guess was
    closer.

    Deliberately NOT an ExecutionError subclass: nothing reached the database,
    so it must not be caught by the route's `except ExecutionError` and turned
    into a generic execution failure.
    """


class ExecutionError(SQLRuntimeError):
    """
    Base class for all database execution errors.

    Subclasses map to specific SQLAlchemy / database error categories.
    The message is always sanitized — raw psycopg tracebacks are never stored.
    """

    def __init__(self, message: str, *, original: Exception | None = None) -> None:
        self.original = original
        super().__init__(message)

    def diagnostic(self, *, max_chars: int = 1000) -> str:
        """
        The database's own error text, for feeding back to the model.

        This is deliberately *less* sanitized than ``str(self)``. The
        executor's _safe_message strips DETAIL/HINT/CONTEXT lines because
        they name columns and constraints, and that is schema information
        an API consumer has no business receiving. But those lines are
        precisely what makes a statement repairable -- Postgres answering
        `column "custmer_id" does not exist` with `HINT: Perhaps you meant
        "customer_id"` has already done the work.

        Sending them to the model leaks nothing the model does not have:
        the repair prompt carries the full schema context anyway, so a hint
        naming a real column tells it nothing new. That equivalence is the
        whole justification for this method, and it is why the result must
        go to the model and *never* into an API response or an audit row --
        audit records keep ``str(self)``.

        Truncated because a stack of nested-exception text can run to
        kilobytes, and every one of them is a token paid for on the retry.
        """
        if self.original is None:
            return str(self)

        # __cause__ is the DBAPI error itself (psycopg's), which carries the
        # DETAIL/HINT lines. The SQLAlchemy wrapper around it appends
        # "[SQL: ...] [parameters: ...]" -- the model's own statement echoed
        # back, which the prompt already includes verbatim.
        raw = str(getattr(self.original, "__cause__", None) or self.original)
        collapsed = " ".join(raw.split())
        return collapsed[:max_chars]


class SyntaxExecutionError(ExecutionError):
    """
    The database rejected the SQL due to a syntax error.
    Maps from sqlalchemy.exc.ProgrammingError.
    """


class ConstraintViolationError(ExecutionError):
    """
    The statement violated a database constraint (unique, FK, check, not-null).
    Maps from sqlalchemy.exc.IntegrityError.
    """


class DatabaseUnavailableError(ExecutionError):
    """
    The target database could not be reached or the connection was dropped.
    Maps from sqlalchemy.exc.OperationalError (non-timeout variant).
    """


class ExecutionTimeoutError(ExecutionError):
    """
    The query exceeded the configured statement timeout.
    Maps from sqlalchemy.exc.OperationalError where the message signals a
    statement_timeout cancellation.
    """


class UnknownExecutionError(ExecutionError):
    """
    Catch-all for database errors that don't map to a specific category.
    """
