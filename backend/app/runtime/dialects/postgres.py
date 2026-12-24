"""PostgreSQL execution behaviour. The reference implementation."""

from sqlalchemy.exc import OperationalError, SQLAlchemyError

from app.runtime.dialects.base import (
    DATABASE_PERMISSION_MESSAGE,
    READ_ONLY_MESSAGE,
    DialectCapabilities,
    ExecutionDialect,
    TimeoutScope,
)
from app.runtime.exceptions import (
    DatabasePermissionError,
    ExecutionError,
    ExecutionTimeoutError,
    LockContentionError,
    ReadOnlyViolationError,
)

#: Error codes PostgreSQL reports when it cancels a statement itself:
#: query_canceled and admin_shutdown respectively.
_TIMEOUT_CODES = frozenset({"57014", "57P01"})

#: deadlock_detected, lock_not_available, serialization_failure. All mean
#: another transaction won; none mean the database is unwell.
_LOCK_CODES = frozenset({"40P01", "55P03", "40001"})

#: read_only_sql_transaction.
_READ_ONLY_CODE = "25006"

#: insufficient_privilege.
_PERMISSION_CODE = "42501"


class PostgresDialect(ExecutionDialect):
    """
    The only dialect here with full write safety, and the only one verified
    against a real server by the test suite.

    Both facts are stated in capabilities rather than assumed by callers.
    """

    name = "postgresql"

    capabilities = DialectCapabilities(
        # statement_timeout applies to every statement, reads and writes
        # alike -- so a runaway UPDATE is bounded, not just a runaway SELECT.
        timeout_scope=TimeoutScope.ALL_STATEMENTS,
        # Verified by the rollback tests in tests/test_execution.py. This
        # claim is what permits preview(), so it must not be made anywhere
        # it has not been proven.
        transactional_preview=True,
        explain=True,
        # Verified by tests/test_read_only.py.
        enforces_read_only=True,
    )

    def apply_timeout(self, conn, timeout_seconds: int) -> None:
        # SET LOCAL scopes this to the surrounding transaction, so it cannot
        # leak onto another statement through a pooled connection.
        #
        # SET does not accept bind parameters (`SET LOCAL statement_timeout
        # = $1` is a syntax error), so the value is interpolated. int() is
        # the guard, and the value is internally computed -- see
        # ExecutionDialect.apply_timeout.
        self._set(conn, f"SET LOCAL statement_timeout = {int(timeout_seconds) * 1000}")

    def begin_read_only(self, conn) -> None:
        # Cannot be undone from inside the statement that follows: PostgreSQL
        # only allows switching back to read-write before the first query.
        self._set(conn, "SET TRANSACTION READ ONLY")

    def require_single_statement(self, conn) -> None:
        # psycopg sends a statement without parameters over the "simple"
        # protocol, which runs every statement in the text. Preparing it uses
        # the extended protocol, where the server refuses more than one.
        # prepared_max=0 discards it again after a successful run. One that
        # fails while running stays until the connection closes, which only
        # matters behind a transaction-mode pooler that does not track
        # prepared statements.
        driver_connection = conn.connection.driver_connection
        driver_connection.prepare_threshold = 0
        driver_connection.prepared_max = 0

    def paginate(self, inner_sql: str, *, limit: int, offset: int) -> str:
        return self._limit_offset(inner_sql, limit=limit, offset=offset)

    def explain_statement(self, sql: str, *, analyze: bool) -> str:
        prefix = "EXPLAIN (FORMAT JSON, ANALYZE)" if analyze else "EXPLAIN (FORMAT JSON)"
        return f"{prefix} {sql}"

    def map_error(self, exc: SQLAlchemyError, message: str) -> ExecutionError | None:
        # Before the OperationalError check: psycopg raises this one as an
        # InternalError.
        if self._vendor_code(exc) == _READ_ONLY_CODE:
            return ReadOnlyViolationError(READ_ONLY_MESSAGE, original=exc)

        if self._vendor_code(exc) == _PERMISSION_CODE:
            return DatabasePermissionError(DATABASE_PERMISSION_MESSAGE, original=exc)

        if not isinstance(exc, OperationalError):
            return None

        # _vendor_code, not orig.pgcode: psycopg 3 spells it `sqlstate`, and
        # reading the wrong name silently returned None here for every
        # error, leaving the English-message fallback below doing all the
        # work. See ExecutionDialect._vendor_code.
        code = self._vendor_code(exc)

        if code in _LOCK_CODES:
            return LockContentionError(
                "Query could not complete — another transaction is holding the rows it "
                "needs. Nothing was changed; try again in a moment.",
                original=exc,
            )

        if code in _TIMEOUT_CODES or "statement timeout" in message.lower():
            return ExecutionTimeoutError(
                "Query timed out — the statement exceeded the maximum allowed execution time",
                original=exc,
            )

        # A statement cancelled for a reason other than the timeout -- most
        # often a standby conflict on a read replica. Still "it did not
        # finish", not "the database is unreachable".
        if "canceling statement" in message.lower():
            return ExecutionTimeoutError("Query was cancelled by the database", original=exc)

        return None

    def connect_args(self, *, connect_timeout_seconds: int) -> dict:
        return {"connect_timeout": int(connect_timeout_seconds)}
