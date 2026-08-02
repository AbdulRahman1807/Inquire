"""Oracle Database execution behaviour."""

from app.runtime.dialects.base import DialectCapabilities, ExecutionDialect


class OracleDialect(ExecutionDialect):
    """
    Present for one reason: Oracle does not understand LIMIT, so falling
    through to GenericDialect would produce a syntax error on every SELECT.

    Everything else is left unclaimed. Oracle's statement-level time limits
    live in Resource Manager consumer groups -- server-side configuration,
    not something a session can set for itself the way PostgreSQL can -- so
    there is no equivalent of `SET LOCAL statement_timeout` to implement
    here, and timeout_scope stays NONE.
    """

    name = "oracle"

    capabilities = DialectCapabilities(
        transactional_preview=False,
        # EXPLAIN PLAN FOR writes the plan into PLAN_TABLE instead of
        # returning it, so a second query is needed to read it back. That
        # does not fit explain_statement()'s "prefix the statement" shape.
        explain=False,
    )

    def paginate(self, inner_sql: str, *, limit: int, offset: int) -> str:
        # Row-limiting clause, Oracle 12c and later. Unlike T-SQL's, this
        # form does not require an ORDER BY.
        return (
            f"SELECT * FROM (\n{inner_sql}\n) _inquire_wrap "
            f"OFFSET {int(offset)} ROWS FETCH NEXT {int(limit)} ROWS ONLY"
        )

    def connect_args(self, *, connect_timeout_seconds: int) -> dict:
        # oracledb spells it `tcp_connect_timeout`, in seconds. Without it
        # there is no bound at all on the connect attempt: a host that drops
        # packets rather than refusing them would hang the request until the
        # OS gave up, which on macOS is well over a minute.
        return {"tcp_connect_timeout": int(connect_timeout_seconds)}
