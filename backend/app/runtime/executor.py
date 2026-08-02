"""
app/runtime/executor.py

SQL executor — executes validated SQL against a target database Engine.

Design decisions:
- Accepts a pre-built ``sqlalchemy.engine.Engine``.
  Never builds URLs, never decrypts passwords, never touches connectors.
  The caller (ExecutionService) is responsible for providing the engine.

- LIMIT/OFFSET is applied via subquery wrapping (not string concatenation
  into the original statement):
      SELECT * FROM (
      <original SQL>
      ) AS _inquire_wrap LIMIT <n> OFFSET <n>
  The original statement is treated as opaque text and is never rewritten,
  beyond stripping a trailing terminator/comment that a subquery can't
  contain (see _strip_trailing_terminator). The newlines matter: a `-- ...`
  comment on the statement's last line would otherwise swallow the closing
  paren and the LIMIT clause.

- Generated SQL is sent with exec_driver_sql(), NOT text(), and with '%'
  doubled for percent-paramstyle drivers. The model's SQL has to reach the
  database as written, and each layer wants to reinterpret it:
      text()           reads `:name` as a bind parameter, so any statement
                       whose *data* contains a colon breaks -- routine in an
                       industrial schema, where historian/OPC tag names look
                       like 'Line1:Machine3:Temp'.
      the DBAPI        reads `%` as a placeholder under psycopg/pymysql's
                       percent paramstyles, so `LIKE '%DROP%'` breaks.
  exec_driver_sql avoids the first; _escape_driver_placeholders avoids the
  second, and the driver reverses the doubling before the statement is sent,
  so the database sees the original text either way.
  LIMIT/OFFSET are int()-coerced before interpolation and never carry caller
  text, the same reasoning _apply_timeout() relies on.

- Timeouts use PostgreSQL's ``SET LOCAL statement_timeout`` mechanism.
  For non-PostgreSQL dialects, the timeout parameter is ignored gracefully
  (the executor checks engine.dialect.name). Future dialects can override
  this behaviour by extending _apply_timeout().

- Row cap: if the result set exceeds max_rows, rows are truncated and
  ``truncated=True`` is set on the result. This protects against accidental
  SELECT * FROM huge_table.

- Error mapping: raw SQLAlchemy exceptions are caught and translated into
  typed ExecutionError subclasses. Raw psycopg tracebacks are never exposed.
"""

import time
from decimal import Decimal
from uuid import UUID

import sqlparse
from sqlparse.tokens import Comment, Punctuation
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import (
    IntegrityError,
    OperationalError,
    ProgrammingError,
    SQLAlchemyError,
    StatementError,
)

from app.runtime.classifier import StatementType, target_table
from app.runtime.exceptions import (
    ConstraintViolationError,
    DatabaseUnavailableError,
    ExecutionTimeoutError,
    SyntaxExecutionError,
    UnknownExecutionError,
)
from app.runtime.models import ExplainResult, PreviewResult, RawExecutionResult

# Postgres error code for query cancellation / statement timeout
_PG_TIMEOUT_CODES = {"57014", "57P01"}

# DBAPI paramstyles in which a bare '%' in the statement text is read as the
# start of a parameter placeholder (psycopg, pymysql). qmark/named styles
# (pyodbc, sqlite3) leave '%' alone.
_PERCENT_PARAMSTYLES = frozenset({"format", "pyformat"})

# Dialects on which preview() is allowed to run a write and roll it back.
#
# Intentionally an allow-list, not a deny-list. A preview that fails to roll
# back applies a change the user explicitly has not confirmed yet, so the
# cost of wrongly including a dialect is far higher than the cost of
# wrongly excluding one -- an excluded dialect just degrades to "no preview
# available", which is honest and harmless.
#
# To add one, verify on that database that: DML inside an explicit
# transaction rolls back fully for its default storage engine (MySQL's
# MyISAM tables do not), and that no statement in the DML set implicitly
# commits. Then add it here and add a rollback test alongside the Postgres
# ones in tests/test_execution.py.
_PREVIEWABLE_DIALECTS = frozenset({"postgresql"})


class SQLExecutor:
    """
    Executes validated SQL against a SQLAlchemy ``Engine``.

    The executor is stateless and thread-safe. Instantiate once and reuse.
    """

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def execute(
        self,
        engine: Engine,
        sql: str,
        *,
        statement_type: StatementType,
        timeout_seconds: int,
        max_rows: int,
        limit: int | None = None,
        offset: int | None = None,
    ) -> RawExecutionResult:
        """
        Execute *sql* against *engine* and return a ``RawExecutionResult``.

        Parameters
        ----------
        engine:
            A pre-built SQLAlchemy engine for the target database.
        sql:
            Validated SQL string (guaranteed SELECT/INSERT/UPDATE/DELETE/DDL
            by the time it arrives here).
        statement_type:
            Classification result from ``classify(sql)``.
        timeout_seconds:
            Maximum allowed execution time. Translated to ``statement_timeout``
            for PostgreSQL; silently ignored for other dialects.
        max_rows:
            Hard cap on returned rows. Results exceeding this are truncated.
        limit / offset:
            Pagination parameters for SELECT statements. Applied via subquery
            wrapping — original SQL is never modified.
        """
        start = time.monotonic()

        try:
            with engine.begin() as conn:
                self._apply_timeout(conn, engine, timeout_seconds)

                if statement_type == StatementType.SELECT:
                    result = self._execute_select(
                        conn,
                        sql,
                        limit=limit,
                        offset=offset,
                        max_rows=max_rows,
                    )
                else:
                    result = self._execute_dml(conn, sql)

            elapsed_ms = round((time.monotonic() - start) * 1000, 2)
            return RawExecutionResult(
                columns=result["columns"],
                rows=result["rows"],
                rows_affected=result["rows_affected"],
                execution_time_ms=elapsed_ms,
                truncated=result.get("truncated", False),
            )

        except SQLAlchemyError as exc:
            elapsed_ms = round((time.monotonic() - start) * 1000, 2)
            raise self._map_error(exc, elapsed_ms) from exc

    def explain(
        self,
        engine: Engine,
        sql: str,
        *,
        analyze: bool = False,
        timeout_seconds: int,
    ) -> ExplainResult:
        """
        Run EXPLAIN [ANALYZE] against *sql* and return the plan rows.

        Does not persist history (the service layer handles that).
        """
        explain_prefix = "EXPLAIN (FORMAT JSON, ANALYZE)" if analyze else "EXPLAIN (FORMAT JSON)"
        explain_sql = f"{explain_prefix} {sql}"

        start = time.monotonic()
        try:
            with engine.begin() as conn:
                self._apply_timeout(conn, engine, timeout_seconds)
                # exec_driver_sql for the same reason as _execute_select:
                # the wrapped statement is the model's SQL and must not have
                # its colons reinterpreted as bind parameters.
                proxy = conn.exec_driver_sql(
                    self._escape_driver_placeholders(conn, explain_sql)
                )
                raw_rows = proxy.fetchall()
                columns = list(proxy.keys())
                plan_rows = [
                    {col: self._serialize_value(val) for col, val in zip(columns, row)}
                    for row in raw_rows
                ]

            elapsed_ms = round((time.monotonic() - start) * 1000, 2)
            return ExplainResult(plan_rows=plan_rows, execution_time_ms=elapsed_ms)

        except SQLAlchemyError as exc:
            elapsed_ms = round((time.monotonic() - start) * 1000, 2)
            raise self._map_error(exc, elapsed_ms) from exc

    def preview(
        self,
        engine: Engine,
        sql: str,
        *,
        statement_type: StatementType,
        timeout_seconds: int,
    ) -> PreviewResult:
        """
        Report what *sql* would change, without changing it.

        The statement is executed inside a transaction that is always rolled
        back, so the row count is the database's own answer rather than an
        estimate from a query plan. This is what lets a plant operator who
        cannot read SQL still make the decision the confirmation step is
        asking them for: "this will change 1,247 rows in production_orders"
        is reviewable, `UPDATE production_orders SET ...` is not.

        Safety
        ------
        The whole value of this method depends on it never committing, so
        the guards are deliberately layered and deliberately conservative:

        1. DDL is never previewed. On MySQL (and others) DDL implicitly
           commits, which would apply the change the user hasn't confirmed
           yet -- the exact catastrophe this feature exists to prevent.
        2. Only dialects known to roll back DML are previewed at all; see
           _PREVIEWABLE_DIALECTS.
        3. The transaction is opened explicitly and rolled back in a
           `finally`. `conn.begin()` is NOT used as a context manager,
           because that commits on success.
        4. The connection is closed by its own `with` block, which rolls
           back any still-open transaction as a second line of defence.

        What a preview cannot tell you
        ------------------------------
        Rollback undoes table data, not everything: sequence/identity values
        consumed by an INSERT are not returned, and triggers with effects
        outside the database (writing to a file, calling a service) will
        have already fired. Treat the row count as accurate and the absence
        of side effects as approximate.

        Cost: the statement really does run, so a heavy UPDATE is paid for
        twice. `timeout_seconds` bounds it exactly as it does a real
        execution.
        """
        if statement_type == StatementType.DDL:
            return PreviewResult(
                unavailable_reason=(
                    "Schema changes are not previewed: on some databases DDL commits "
                    "immediately and could not be rolled back."
                )
            )

        if statement_type == StatementType.SELECT:
            return PreviewResult(
                unavailable_reason="SELECT does not change anything, so there is nothing to preview."
            )

        dialect_name = engine.dialect.name
        if dialect_name not in _PREVIEWABLE_DIALECTS:
            return PreviewResult(
                unavailable_reason=(
                    f"Preview is not enabled for '{dialect_name}' connections, because "
                    "rolling the statement back has not been verified on that database."
                )
            )

        start = time.monotonic()
        table = target_table(sql)

        with engine.connect() as conn:
            transaction = conn.begin()
            try:
                self._apply_timeout(conn, engine, timeout_seconds)
                proxy = conn.exec_driver_sql(self._escape_driver_placeholders(conn, sql))
                rows_affected = proxy.rowcount if proxy.rowcount >= 0 else 0
                elapsed_ms = round((time.monotonic() - start) * 1000, 2)
                return PreviewResult(
                    rows_affected=rows_affected,
                    target_table=table,
                    execution_time_ms=elapsed_ms,
                )
            except SQLAlchemyError as exc:
                # A statement that fails here would have failed on execute
                # too. Surfacing that now is the point, not a shortcoming.
                mapped = self._map_error(exc, round((time.monotonic() - start) * 1000, 2))
                return PreviewResult(target_table=table, error=str(mapped))
            finally:
                transaction.rollback()

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _apply_timeout(conn, engine: Engine, timeout_seconds: int) -> None:
        """
        Apply a statement-level timeout for the current transaction.

        Only implemented for PostgreSQL. Other dialects log a no-op.

        PostgreSQL's SET/SET LOCAL commands do not accept bind parameters
        (`SET LOCAL statement_timeout = $1` is a syntax error) -- the value
        must be interpolated directly. This is safe here: timeout_ms is
        always an internally-computed int (timeout_seconds is validated as
        1-300 by ExecuteRequest/ExplainRequest), never raw user text.
        """
        if engine.dialect.name == "postgresql":
            timeout_ms = int(timeout_seconds) * 1000
            conn.execute(text(f"SET LOCAL statement_timeout = {timeout_ms}"))

    @staticmethod
    def _execute_select(
        conn,
        sql: str,
        *,
        limit: int | None,
        offset: int | None,
        max_rows: int,
    ) -> dict:
        """
        Execute a SELECT using subquery-wrapped pagination.

        The original SQL is placed inside a subquery, on its own line:
            SELECT * FROM (
            <original>
            ) AS _inquire_wrap LIMIT <n> OFFSET <n>

        See the module docstring for why the newlines are load-bearing and
        why this goes through exec_driver_sql() rather than text().
        """
        effective_limit = min(limit or max_rows, max_rows)
        effective_offset = offset or 0

        inner_sql = SQLExecutor._strip_trailing_terminator(sql)

        # int() is the whole guard here: these two values are the only
        # things interpolated, and neither can carry caller text.
        row_budget = int(effective_limit) + 1
        skip = int(effective_offset)

        wrapped = (
            f"SELECT * FROM (\n{inner_sql}\n) AS _inquire_wrap "
            f"LIMIT {row_budget} OFFSET {skip}"
        )
        proxy = conn.exec_driver_sql(SQLExecutor._escape_driver_placeholders(conn, wrapped))
        raw_rows = proxy.fetchall()
        columns = list(proxy.keys())

        truncated = len(raw_rows) > effective_limit
        if truncated:
            raw_rows = raw_rows[:effective_limit]

        serialized_rows = [
            {col: SQLExecutor._serialize_value(val) for col, val in zip(columns, row)}
            for row in raw_rows
        ]

        return {
            "columns": columns,
            "rows": serialized_rows,
            "rows_affected": len(serialized_rows),
            "truncated": truncated,
        }

    @staticmethod
    def _escape_driver_placeholders(conn, sql: str) -> str:
        """
        Double every '%' so the DBAPI doesn't read it as a placeholder.

        Statements reach the driver through exec_driver_sql (see the module
        docstring), which means the DBAPI's own paramstyle applies to the
        raw text. Under psycopg/pymysql an ordinary ``LIKE '%DROP%'`` is
        read as a malformed placeholder and the statement fails outright.
        Doubling is reversed by the driver before the statement is sent, so
        the database receives exactly what the model wrote.

        No-op for qmark/named paramstyles (pyodbc, sqlite3), where '%' has
        no special meaning and doubling it would corrupt the statement.
        """
        if conn.dialect.paramstyle in _PERCENT_PARAMSTYLES:
            return sql.replace("%", "%%")
        return sql

    @staticmethod
    def _strip_trailing_terminator(sql: str) -> str:
        """
        Drop the trailing statement terminator and any trailing comments.

        ``SELECT ... ; -- note`` is a perfectly valid statement on its own,
        but both the semicolon and the comment are fatal once it's nested
        inside a subquery: the semicolon closes the enclosing statement
        early, and a line comment swallows the closing paren and the LIMIT
        clause that follow it. Models emit both routinely.

        Only *trailing* tokens are removed -- comments in the middle of the
        statement are left exactly as written, since the newline-wrapped
        subquery handles those safely.
        """
        stripped = sql.strip()

        try:
            parsed = sqlparse.parse(stripped)
        except Exception:
            return stripped.rstrip(";")

        if not parsed:
            return stripped.rstrip(";")

        tokens = list(parsed[0].flatten())
        while tokens:
            last = tokens[-1]
            is_droppable = (
                last.is_whitespace
                or (last.ttype is not None and last.ttype in Comment)
                or (last.ttype is Punctuation and last.value == ";")
            )
            if not is_droppable:
                break
            tokens.pop()

        return "".join(token.value for token in tokens).strip()

    @staticmethod
    def _execute_dml(conn, sql: str) -> dict:
        """
        Execute INSERT / UPDATE / DELETE / DDL and return affected row count.

        exec_driver_sql, not text(), for the same reason as _execute_select:
        the model's statement must reach the driver unreinterpreted.
        """
        proxy = conn.exec_driver_sql(SQLExecutor._escape_driver_placeholders(conn, sql))
        return {
            "columns": [],
            "rows": [],
            "rows_affected": proxy.rowcount if proxy.rowcount >= 0 else 0,
        }

    @staticmethod
    def _serialize_value(value) -> object:
        """
        Convert non-JSON-serializable Python types to safe equivalents.

        Called on every cell value before the result leaves the executor.
        """
        if isinstance(value, Decimal):
            return float(value)
        if isinstance(value, UUID):
            return str(value)
        # datetime, date, time — convert to ISO-8601 string
        if hasattr(value, "isoformat"):
            return value.isoformat()
        if isinstance(value, memoryview | bytes):
            return value.hex() if isinstance(value, bytes) else bytes(value).hex()
        return value

    @staticmethod
    def _map_error(exc: SQLAlchemyError, execution_time_ms: float):  # noqa: ARG004
        """
        Translate a raw SQLAlchemy exception into a typed ExecutionError subclass.

        Raw psycopg tracebacks are never re-raised or stored.
        """
        message = str(exc.__cause__ or exc)

        # PostgreSQL timeout: OperationalError with pgcode 57014
        if isinstance(exc, OperationalError):
            pgcode = getattr(getattr(exc, "orig", None), "pgcode", None)
            if pgcode in _PG_TIMEOUT_CODES or "statement timeout" in message.lower():
                return ExecutionTimeoutError(
                    "Query timed out — the statement exceeded the maximum allowed execution time",
                    original=exc,
                )
            # Check for "canceling statement due to conflict" too
            if "canceling statement" in message.lower():
                return ExecutionTimeoutError(
                    "Query was cancelled by the database",
                    original=exc,
                )
            return DatabaseUnavailableError(
                "Database connection error — the target database may be unavailable",
                original=exc,
            )

        if isinstance(exc, ProgrammingError):
            return SyntaxExecutionError(
                f"SQL syntax error — {_safe_message(message)}",
                original=exc,
            )

        if isinstance(exc, IntegrityError):
            return ConstraintViolationError(
                f"Constraint violation — {_safe_message(message)}",
                original=exc,
            )

        return UnknownExecutionError(
            f"Query execution failed — {_safe_message(message)}",
            original=exc,
        )


def _safe_message(raw: str) -> str:
    """
    Return a sanitized, single-line version of a database error message.

    Strips psycopg internal detail lines (DETAIL, HINT, CONTEXT) which often
    contain schema information that shouldn't reach the API consumer.
    """
    lines = [
        line.strip()
        for line in raw.splitlines()
        if line.strip() and not line.strip().upper().startswith(("DETAIL:", "HINT:", "CONTEXT:"))
    ]
    return " | ".join(lines[:3]) if lines else "unexpected error"
