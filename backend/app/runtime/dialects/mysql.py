"""MySQL / MariaDB execution behaviour."""

from sqlalchemy import text
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from app.runtime.dialects.base import (
    READ_ONLY_MESSAGE,
    DialectCapabilities,
    ExecutionDialect,
    TimeoutScope,
)
from app.runtime.exceptions import (
    ExecutionError,
    ExecutionTimeoutError,
    LockContentionError,
    ReadOnlyViolationError,
)

#: ER_QUERY_TIMEOUT (max_execution_time exceeded) and ER_QUERY_INTERRUPTED
#: (killed, e.g. by an administrator or a client-side cancel).
_TIMEOUT_ERRNOS = frozenset({3024, 1317})

#: ER_LOCK_WAIT_TIMEOUT and ER_LOCK_DEADLOCK. Routine on a database with
#: concurrent writers, and not an outage -- see LockContentionError.
_LOCK_ERRNOS = frozenset({1205, 1213})

#: ER_CANT_EXECUTE_IN_READ_ONLY_TRANSACTION.
_READ_ONLY_ERRNO = 1792

#: Storage engines whose rollback actually undoes a write, so a preview can
#: measure a statement without applying it. An allow-list on purpose: the
#: cost of wrongly including an engine is an unconfirmed write reaching the
#: user's data, and the cost of wrongly excluding one is a missing number.
#: MyISAM, MEMORY, ARCHIVE and CSV all ignore transactions.
_ROLLBACK_SAFE_ENGINES = frozenset({"INNODB"})


class MySQLDialect(ExecutionDialect):
    """
    MySQL executes fine here; what it cannot do is bound a runaway *write*.

    `max_execution_time` applies only to read-only SELECT statements. That
    is the server's documented behaviour, not a gap in this implementation:
    there is no session variable that will stop a long-running UPDATE or
    DELETE. So timeout_scope is SELECT_ONLY, capabilities.bounds_writes is
    False, and anything relying on writes being time-bounded has to see that
    and act on it rather than assume parity with PostgreSQL.

    MariaDB reports itself under the same SQLAlchemy dialect name but spells
    the variable `max_statement_time`, in *seconds* rather than milliseconds.
    apply_timeout below handles the split; without it, MariaDB would take a
    millisecond value as seconds and set a timeout roughly a thousand times
    too long -- silently, since an unknown variable is only an error, and
    this one is not unknown, just different.
    """

    name = "mysql"

    capabilities = DialectCapabilities(
        timeout_scope=TimeoutScope.SELECT_ONLY,
        # True in principle only. InnoDB -- the default engine since 5.5 and
        # what the overwhelming majority of tables use -- rolls back
        # correctly, and tests/test_dialect_mysql.py proves it against a real
        # server. MyISAM silently does not, also proved there. So the final
        # decision is per statement, in preview_blocker below; this flag only
        # says the database is capable of it at all.
        transactional_preview=True,
        explain=True,
        # Verified by tests/test_dialect_mysql.py, MyISAM included.
        enforces_read_only=True,
    )

    def apply_timeout(self, conn, timeout_seconds: int) -> None:
        seconds = int(timeout_seconds)
        if getattr(conn.dialect, "is_mariadb", False):
            self._set(conn, f"SET SESSION max_statement_time = {seconds}")
        else:
            self._set(conn, f"SET SESSION max_execution_time = {seconds * 1000}")

    def begin_read_only(self, conn) -> None:
        # Not SET TRANSACTION READ ONLY, which only affects the *next*
        # transaction and is an error once one is open.
        self._set(conn, "START TRANSACTION READ ONLY")

    def preview_blocker(self, conn, *, table: str | None) -> str | None:
        """
        Allow a preview only against a table whose storage engine rolls back.

        MyISAM ignores transactions entirely: the DELETE inside a rolled-back
        transaction is applied and stays applied. Previewing one would delete
        the user's rows while reporting how many it "would" delete -- so the
        engine is checked before anything runs, not after.

        Fails closed on every uncertainty: an undetermined table name, a
        table the query cannot find, or a lookup that errors all block the
        preview. The user loses a row count and still gets the confirmation
        step, which is the half that actually protects them.
        """
        if not table:
            return (
                "Preview needs to know which table this statement writes to, and that "
                "could not be determined from the SQL."
            )

        row = conn.execute(
            text(
                "SELECT ENGINE FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :name"
            ),
            {"name": table},
        ).fetchone()

        if row is None or row[0] is None:
            return (
                f"Preview could not confirm the storage engine for '{table}', so the "
                "statement was not run to measure it."
            )

        engine_name = str(row[0])
        if engine_name.upper() not in _ROLLBACK_SAFE_ENGINES:
            return (
                f"Preview is not available for '{table}': it uses the {engine_name} "
                "storage engine, which does not roll back, so measuring the change "
                "would apply it."
            )

        return None

    def paginate(self, inner_sql: str, *, limit: int, offset: int) -> str:
        return self._limit_offset(inner_sql, limit=limit, offset=offset)

    def explain_statement(self, sql: str, *, analyze: bool) -> str:
        # EXPLAIN ANALYZE (8.0.18+) actually runs the statement and returns a
        # tree-format report; FORMAT=JSON is the plan-only form.
        return f"EXPLAIN ANALYZE {sql}" if analyze else f"EXPLAIN FORMAT=JSON {sql}"

    def map_error(self, exc: SQLAlchemyError, message: str) -> ExecutionError | None:
        if not isinstance(exc, OperationalError):
            return None

        errno = self._vendor_code(exc)

        if errno == _READ_ONLY_ERRNO:
            return ReadOnlyViolationError(READ_ONLY_MESSAGE, original=exc)

        if errno in _LOCK_ERRNOS:
            return LockContentionError(
                "Query could not complete — another transaction is holding the rows it "
                "needs. Nothing was changed; try again in a moment.",
                original=exc,
            )

        if errno in _TIMEOUT_ERRNOS or "exceeded the execution time limit" in message.lower():
            return ExecutionTimeoutError(
                "Query timed out — the statement exceeded the maximum allowed execution time",
                original=exc,
            )
        return None

    def connect_args(self, *, connect_timeout_seconds: int) -> dict:
        return {"connect_timeout": int(connect_timeout_seconds)}
