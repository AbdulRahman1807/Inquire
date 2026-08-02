"""Microsoft SQL Server execution behaviour."""

from app.runtime.dialects.base import (
    DialectCapabilities,
    ExecutionDialect,
    TimeoutScope,
)


class MSSQLDialect(ExecutionDialect):
    """
    SQL Server has no server-side statement timeout, and that is the fact
    callers most need from this class.

    There is no equivalent of `statement_timeout` or `max_execution_time`.
    What exists is a *client-side* query timeout on the driver: pyodbc stops
    waiting and raises, but the query carries on running on the server,
    holding its locks, until it finishes on its own. Reporting that as a
    bounded query would be a lie in exactly the direction that matters, so
    timeout_scope is NONE and nothing here pretends otherwise.

    Pagination is the other real difference. T-SQL has no LIMIT, and its
    OFFSET/FETCH form is only legal after an ORDER BY -- which the model's
    statement may not have, and which this layer must not invent, since
    imposing an order changes which rows a paged query returns. See
    paginate() for how each case is handled.
    """

    name = "mssql"

    capabilities = DialectCapabilities(
        timeout_scope=TimeoutScope.NONE,
        transactional_preview=False,
        # EXPLAIN has no T-SQL equivalent that can prefix a statement:
        # SET SHOWPLAN_XML ON is a separate statement that changes the
        # connection's mode, so it cannot be expressed through
        # explain_statement() and is not offered.
        explain=False,
    )

    def paginate(self, inner_sql: str, *, limit: int, offset: int) -> str:
        row_limit = int(limit)
        skip = int(offset)

        if skip == 0:
            # TOP needs no ORDER BY, so the common case leaves the model's
            # statement completely untouched.
            return f"SELECT TOP ({row_limit}) * FROM (\n{inner_sql}\n) AS _inquire_wrap"

        # OFFSET is only valid after an ORDER BY. `ORDER BY (SELECT NULL)` is
        # the standard way to satisfy the parser without imposing a real
        # ordering -- which matters, because an offset into an unordered
        # result is not meaningful in the first place, and inventing a sort
        # column here would silently change which rows the caller gets.
        return (
            f"SELECT * FROM (\n{inner_sql}\n) AS _inquire_wrap "
            f"ORDER BY (SELECT NULL) OFFSET {skip} ROWS FETCH NEXT {row_limit} ROWS ONLY"
        )

    def connect_args(self, *, connect_timeout_seconds: int) -> dict:
        # pyodbc's keyword is `timeout`. Passing psycopg's `connect_timeout`
        # here is not ignored -- it is rejected, and the connection fails
        # outright.
        return {"timeout": int(connect_timeout_seconds)}
