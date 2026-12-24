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


# How each permission reads to the person who was refused. They see this
# message in the chat, so it names the action rather than the code.
_PERMISSION_ACTIONS: dict[str, str] = {
    "execution:select": "read data",
    "execution:insert": "add data",
    "execution:update": "change data",
    "execution:delete": "delete data",
    "execution:ddl": "change the database structure",
    "execution:explain": "view query plans",
    "execution:history": "view query history",
    "execution:read": "view query records",
}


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
        action = _PERMISSION_ACTIONS.get(required, "run this statement")
        super().__init__(
            f"You don't have permission to {action}. Ask an administrator if you need access."
        )


class TableAccessDeniedError(InsufficientRuntimePermissionsError):
    """
    Raised when a statement touches a table none of the caller's roles was
    given, or when the tables it touches could not be established.

    A permission error, so every route already answers it with a 403.
    """

    def __init__(self, message: str, *, required: str) -> None:
        super().__init__(required=required, granted=set())
        self.args = (message,)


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


class LockContentionError(ExecutionError):
    """
    The statement lost a fight with another transaction over the same rows.

    Covers lock-wait timeouts, deadlocks and serialization failures. All
    arrive as an ordinary OperationalError and used to fall through to
    DatabaseUnavailableError -- telling an operator their database might be
    down when it was busy, which sends them to check the network for a
    contended row. On a plant database with concurrent writers this is a
    routine event, not an outage.

    Distinct from ExecutionTimeoutError because the remedy differs: a
    statement that exceeded its time limit was too expensive and should be
    narrowed, while this one was fine and simply needs running again once
    the other transaction finishes.

    Deliberately not repairable by self-correction. The SQL was never the
    problem, so regenerating it would spend an LLM call to produce the same
    statement -- see OrchestrationService._is_repairable, which fires only
    on SyntaxExecutionError.
    """


class ReadOnlyViolationError(ExecutionError):
    """
    A statement run as a read tried to write or lock, and the database refused.

    Not repairable by self-correction, for the same reason as
    LockContentionError: the SQL parsed, it was simply not allowed.
    """


class DatabasePermissionError(ExecutionError):
    """
    The connection's own database login is not allowed to do this.

    Separate from InsufficientRuntimePermissionsError, which is Inquire
    refusing the user. Not repairable: different SQL would not help.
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


class UnsupportedDialectError(SQLRuntimeError):
    """
    The database is not one this system supports.

    Support here means a hand-written dialect whose capabilities have been
    checked against a real server of that database -- not "SQLAlchemy has a
    driver for it". The two are very different claims, and only the second
    one is free.

    Refusing is the point. An earlier design fell back to a generic
    least-common-denominator implementation for anything unrecognised, on
    the reasoning that a working query beats a rejection. But a connection
    that succeeds is read by everyone downstream as a connection this system
    stands behind, and the whole failure this subsystem was built to correct
    was a database that *looked* supported while silently lacking
    runaway-query control. A clear refusal is a better answer than a
    half-guarantee nobody asked for.
    """


class UnsupportedOperationError(SQLRuntimeError):
    """
    The target database has no equivalent of the requested operation.

    Not an ExecutionError: nothing was sent to the database and nothing
    failed there. This is the runtime declining up front, because the
    dialect declared it cannot do this -- SQL Server has no EXPLAIN that can
    prefix a statement, Oracle's writes its plan to a table rather than
    returning it. Saying so plainly beats sending syntax the database will
    reject and reporting the resulting parse error as if the user's SQL were
    at fault.
    """
