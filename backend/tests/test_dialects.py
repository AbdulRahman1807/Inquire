"""
tests/test_dialects.py

Unit tests for app/runtime/dialects -- pure Python, no database.

These cover the two things the multi-database design rests on:

1. **Syntax is per-database.** LIMIT is not universal. A wrapper built for
   PostgreSQL produces a syntax error on SQL Server and Oracle, and that was
   the state of the executor before this layer existed.

2. **Capabilities are declared honestly.** The failure this design exists to
   prevent is not "MySQL is unsupported" -- it is "MySQL looked supported
   and silently had no runaway-query control". So the assertions below are
   as much about what each dialect *refuses to claim* as what it implements.

Verifying a capability against a real server is a separate job from
asserting it is declared. These tests prove the declarations are what we
intend; only tests against a real server of that database can prove a
declaration is true. PostgreSQL is the only dialect that currently has both.
"""

import uuid
from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError

from app.models.database_connection import DatabaseDialect
from app.runtime.dialects import SUPPORTED, TimeoutScope, get_dialect
from app.runtime.exceptions import (
    ExecutionTimeoutError,
    LockContentionError,
    UnsupportedDialectError,
)

SUPPORTED_NAMES = ("postgresql", "mysql", "mssql", "oracle")


class TestRegistry:
    def test_known_dialects_resolve(self):
        for name in SUPPORTED_NAMES:
            assert get_dialect(name).name == name

    def test_an_unsupported_database_is_refused_not_approximated(self):
        """
        The design decision this asserts: a database nobody wrote a dialect
        for is rejected, rather than handed a least-common-denominator
        implementation that would connect while guaranteeing nothing. A
        successful connection reads as one this system stands behind.
        """
        for name in ("duckdb", "snowflake", "clickhouse", "cockroachdb"):
            with pytest.raises(UnsupportedDialectError):
                get_dialect(name)

    def test_the_refusal_names_what_is_supported(self):
        """A rejection the user can act on beats a bare "no"."""
        with pytest.raises(UnsupportedDialectError) as excinfo:
            get_dialect("duckdb")
        for name in SUPPORTED_NAMES:
            assert name in str(excinfo.value)

    def test_missing_dialect_name_is_refused(self):
        for value in (None, ""):
            with pytest.raises(UnsupportedDialectError):
                get_dialect(value)

    def test_every_storable_dialect_can_actually_be_executed_against(self):
        """
        DatabaseDialect is what a user may store a connection for. A value
        in it with no ExecutionDialect behind it would let someone create a
        connection, refresh its schema and generate SQL, then fail only at
        the moment they run something.
        """
        assert SUPPORTED == frozenset(DatabaseDialect)

    def test_connector_registry_agrees_with_the_dialect_registry(self):
        """The import-time guard in app/connectors/registry.py, asserted."""
        from app.connectors.registry import _CONNECTOR_CLASSES

        assert set(_CONNECTOR_CLASSES) == set(SUPPORTED)


class TestCapabilityHonesty:
    """
    What each database is allowed to claim. Changing any of these assertions
    should require having done the work to make the new claim true.
    """

    def test_postgres_is_the_only_dialect_that_bounds_writes(self):
        assert get_dialect("postgresql").capabilities.bounds_writes is True
        for name in ("mysql", "mssql", "oracle"):
            assert get_dialect(name).capabilities.bounds_writes is False

    def test_mysql_bounds_reads_only(self):
        """
        max_execution_time applies to read-only SELECTs and nothing else.
        A runaway UPDATE on MySQL is genuinely unbounded, and the capability
        has to say so rather than round up to "has timeouts".
        """
        caps = get_dialect("mysql").capabilities
        assert caps.timeout_scope is TimeoutScope.SELECT_ONLY
        assert caps.bounds_writes is False

    def test_sqlserver_declares_no_server_side_timeout(self):
        assert get_dialect("mssql").capabilities.timeout_scope is TimeoutScope.NONE

    def test_only_verified_dialects_claim_transactional_preview(self):
        """
        preview() runs a real write and relies on the rollback undoing it.
        A wrong claim here applies a change the user has not confirmed, so a
        dialect must not claim it until a rollback test against a real
        server of that database passes.

        Postgres and MySQL have that (tests/test_execution.py and
        tests/test_dialect_mysql.py). SQL Server and Oracle do not.
        """
        for name in ("postgresql", "mysql"):
            assert get_dialect(name).capabilities.transactional_preview is True
        for name in ("mssql", "oracle"):
            assert get_dialect(name).capabilities.transactional_preview is False

    def test_only_verified_dialects_claim_to_enforce_read_only(self):
        """Proved in tests/test_read_only.py and tests/test_dialect_mysql.py."""
        for name in ("postgresql", "mysql"):
            assert get_dialect(name).capabilities.enforces_read_only is True
        for name in ("mssql", "oracle"):
            assert get_dialect(name).capabilities.enforces_read_only is False

    def test_mysql_defers_the_final_preview_decision_to_the_table(self):
        """
        The capability flag is necessary but not sufficient on MySQL: whether
        a rollback works depends on the target table's storage engine, which
        no dialect-level flag can express. preview_blocker has the last word,
        and must refuse when it cannot identify the table.
        """
        assert get_dialect("mysql").preview_blocker(None, sql="DELETE FROM") is not None

    def test_dialects_with_uniform_rollback_do_not_block(self):
        """Postgres rolls back the same way regardless of table."""
        assert get_dialect("postgresql").preview_blocker(None, sql="DELETE FROM anything") is None

    def test_a_new_dialect_starts_out_claiming_nothing(self):
        """
        DialectCapabilities defaults to its least capable value on every
        field, so a dialect that declares nothing under-promises. Each claim
        has to be added deliberately -- which is what makes "only what we
        can confidently work with" enforceable rather than aspirational.
        """
        from app.runtime.dialects.base import DialectCapabilities

        caps = DialectCapabilities()
        assert caps.timeout_scope is TimeoutScope.NONE
        assert caps.transactional_preview is False
        assert caps.explain is False
        assert caps.enforces_read_only is False
        assert caps.bounds_writes is False


class TestPagination:
    INNER = "SELECT id FROM users"

    def test_limit_offset_dialects(self):
        for name in ("postgresql", "mysql"):
            wrapped = get_dialect(name).paginate(self.INNER, limit=11, offset=0)
            assert wrapped.rstrip().endswith("LIMIT 11 OFFSET 0")
            assert "_inquire_wrap" in wrapped

    def test_the_statement_is_wrapped_not_rewritten(self):
        """
        The inner statement must survive verbatim, on its own line. The
        newlines are load-bearing: a trailing `-- comment` would otherwise
        swallow the closing paren and everything after it.
        """
        for name in SUPPORTED_NAMES:
            wrapped = get_dialect(name).paginate(self.INNER, limit=5, offset=0)
            assert f"(\n{self.INNER}\n)" in wrapped

    def test_sqlserver_uses_top_when_there_is_no_offset(self):
        """
        The common case. TOP needs no ORDER BY, so nothing is imposed on the
        model's statement.
        """
        wrapped = get_dialect("mssql").paginate(self.INNER, limit=11, offset=0)
        assert wrapped.startswith("SELECT TOP (11)")
        assert "LIMIT" not in wrapped
        assert "ORDER BY" not in wrapped

    def test_sqlserver_offset_supplies_the_order_by_that_fetch_requires(self):
        """
        T-SQL rejects OFFSET without ORDER BY. `(SELECT NULL)` satisfies the
        parser without imposing a real ordering -- inventing a sort column
        would silently change which rows come back.
        """
        wrapped = get_dialect("mssql").paginate(self.INNER, limit=11, offset=20)
        assert "ORDER BY (SELECT NULL)" in wrapped
        assert "OFFSET 20 ROWS FETCH NEXT 11 ROWS ONLY" in wrapped

    def test_oracle_uses_fetch_next_and_needs_no_order_by(self):
        wrapped = get_dialect("oracle").paginate(self.INNER, limit=11, offset=20)
        assert "OFFSET 20 ROWS FETCH NEXT 11 ROWS ONLY" in wrapped
        assert "LIMIT" not in wrapped
        assert "ORDER BY" not in wrapped

    @pytest.mark.parametrize("name", SUPPORTED_NAMES)
    def test_limit_and_offset_are_int_coerced_on_every_dialect(self, name):
        """
        Both values are interpolated rather than bound -- text() can't be
        used here (see the executor module docstring) -- so int() coercion
        is the only guard, and it has to hold on every implementation, not
        just the reference one.
        """
        dialect = get_dialect(name)
        with pytest.raises((TypeError, ValueError)):
            dialect.paginate("SELECT 1", limit="1; DROP TABLE users", offset=0)
        with pytest.raises((TypeError, ValueError)):
            dialect.paginate("SELECT 1", limit=10, offset="0; DROP TABLE users")


class TestTimeouts:
    @staticmethod
    def _executed_sql(dialect, timeout_seconds, *, is_mariadb=False):
        conn = MagicMock()
        conn.dialect.is_mariadb = is_mariadb
        dialect.apply_timeout(conn, timeout_seconds)
        if not conn.execute.called:
            return None
        return str(conn.execute.call_args[0][0])

    def test_postgres_sets_statement_timeout_in_milliseconds(self):
        sql = self._executed_sql(get_dialect("postgresql"), 30)
        assert sql == "SET LOCAL statement_timeout = 30000"

    def test_mysql_sets_max_execution_time_in_milliseconds(self):
        sql = self._executed_sql(get_dialect("mysql"), 30)
        assert sql == "SET SESSION max_execution_time = 30000"

    def test_mariadb_uses_its_own_variable_in_seconds(self):
        """
        MariaDB reports as dialect "mysql" but spells this `max_statement_time`
        in seconds. Sending it a millisecond value would set a limit roughly
        1000x too long -- silently, since the statement itself is valid.
        """
        sql = self._executed_sql(get_dialect("mysql"), 30, is_mariadb=True)
        assert sql == "SET SESSION max_statement_time = 30"

    def test_dialects_without_a_server_side_timeout_issue_no_statement(self):
        for name in ("mssql", "oracle"):
            assert self._executed_sql(get_dialect(name), 30) is None

    @pytest.mark.parametrize("name", ["postgresql", "mysql"])
    def test_timeout_value_is_int_coerced(self, name):
        with pytest.raises((TypeError, ValueError)):
            self._executed_sql(get_dialect(name), "30; DROP TABLE users")


class TestVendorErrorCodes:
    """
    Reading the driver's error code by the wrong attribute name fails
    silently: the lookup returns None, every code branch is skipped, and
    whatever message-matching fallback exists quietly carries the logic on
    its own.

    That is not hypothetical. This code read `pgcode` -- psycopg *2*'s name
    -- while the project runs psycopg 3, where it is `sqlstate`. The
    PostgreSQL timeout check never matched on a code once; timeouts were
    identified solely by finding the English words "statement timeout" in
    the message, so a server with a non-English lc_messages would have
    reported every timeout as "the database may be unavailable".
    """

    @staticmethod
    def _exc(**orig_attrs):
        exc = OperationalError("boom", None, None)
        exc.orig = MagicMock(spec_set=list(orig_attrs), **orig_attrs)
        return exc

    def test_psycopg3_sqlstate_is_read(self):
        from app.runtime.dialects.base import ExecutionDialect

        assert ExecutionDialect._vendor_code(self._exc(sqlstate="57014")) == "57014"

    def test_psycopg2_pgcode_is_still_read(self):
        from app.runtime.dialects.base import ExecutionDialect

        assert ExecutionDialect._vendor_code(self._exc(pgcode="57014")) == "57014"

    def test_pymysql_errno_in_args_is_read(self):
        from app.runtime.dialects.base import ExecutionDialect

        assert ExecutionDialect._vendor_code(self._exc(args=(1205, "Lock wait timeout"))) == 1205

    def test_no_code_available_returns_none_rather_than_guessing(self):
        from app.runtime.dialects.base import ExecutionDialect

        assert ExecutionDialect._vendor_code(self._exc(args=())) is None
        assert ExecutionDialect._vendor_code(OperationalError("boom", None, None)) is None

    def test_postgres_timeout_is_detected_without_relying_on_the_message(self):
        """
        The regression guard. An empty message must not stop a timeout being
        recognised, because on a non-English server that is effectively the
        situation.
        """
        exc = self._exc(sqlstate="57014")
        assert isinstance(get_dialect("postgresql").map_error(exc, ""), ExecutionTimeoutError)


class TestLockContention:
    """
    Losing a race for a row is not an outage.

    All of these arrive as a plain OperationalError and used to fall through
    to DatabaseUnavailableError -- telling an operator their database might
    be down when it was merely busy, which sends them to check the network
    for a contended row.
    """

    @staticmethod
    def _exc(**orig_attrs):
        exc = OperationalError("boom", None, None)
        exc.orig = MagicMock(spec_set=list(orig_attrs), **orig_attrs)
        return exc

    @pytest.mark.parametrize(
        "sqlstate", ["40P01", "55P03", "40001"]
    )  # deadlock, lock_not_available, serialization_failure
    def test_postgres_lock_codes_map_to_lock_contention(self, sqlstate):
        mapped = get_dialect("postgresql").map_error(self._exc(sqlstate=sqlstate), "")
        assert isinstance(mapped, LockContentionError)

    @pytest.mark.parametrize("errno", [1205, 1213])  # lock wait timeout, deadlock
    def test_mysql_lock_errnos_map_to_lock_contention(self, errno):
        mapped = get_dialect("mysql").map_error(self._exc(args=(errno, "lock")), "")
        assert isinstance(mapped, LockContentionError)

    def test_lock_contention_is_not_a_timeout(self):
        """
        The remedy differs, so the type must. A timed-out statement was too
        expensive and should be narrowed; this one was fine and needs
        running again.
        """
        mapped = get_dialect("postgresql").map_error(self._exc(sqlstate="40P01"), "")
        assert not isinstance(mapped, ExecutionTimeoutError)

    def test_lock_contention_is_never_self_corrected(self):
        """
        The SQL was never the problem, so regenerating it would spend an LLM
        call to produce the same statement.
        """
        from app.services.orchestration_service import OrchestrationService
        from app.services.sql_generation_service import ChatResult

        chat_result = ChatResult(
            conversation_id=uuid.uuid4(),
            message_id=uuid.uuid4(),
            sql="SELECT 1",
            explanation="",
            provider="",
            statement_type="SELECT",
        )
        error = LockContentionError("busy")
        assert OrchestrationService._is_repairable(chat_result, error) is False


class TestErrorMapping:
    def test_postgres_timeout_code_maps_to_timeout(self):
        exc = OperationalError("canceling statement", None, None)
        exc.orig = MagicMock(pgcode="57014")
        mapped = get_dialect("postgresql").map_error(exc, "canceling statement due to timeout")
        assert isinstance(mapped, ExecutionTimeoutError)

    def test_mysql_timeout_errno_maps_to_timeout(self):
        """
        Without this, a MySQL timeout falls through to "the database may be
        unavailable" -- sending an operator to check the network for a query
        that simply ran too long.
        """
        exc = OperationalError("timeout", None, None)
        exc.orig = MagicMock(args=(3024, "Query execution was interrupted"))
        mapped = get_dialect("mysql").map_error(exc, "Query execution was interrupted")
        assert isinstance(mapped, ExecutionTimeoutError)

    def test_a_plain_operational_error_is_declined_not_claimed(self):
        """
        Declining lets the executor's generic mapping produce
        DatabaseUnavailableError. A dialect must not swallow errors it has
        no specific opinion about.
        """
        exc = OperationalError("connection refused", None, None)
        exc.orig = MagicMock(pgcode=None, args=())
        assert get_dialect("postgresql").map_error(exc, "connection refused") is None
        assert get_dialect("mysql").map_error(exc, "connection refused") is None

    @pytest.mark.parametrize("exc_class", [ProgrammingError, IntegrityError])
    def test_non_operational_errors_are_left_to_the_generic_mapping(self, exc_class):
        exc = exc_class("boom", None, None)
        for name in SUPPORTED_NAMES:
            assert get_dialect(name).map_error(exc, "boom") is None


class TestDialectAwareFewShots:
    """
    The prompt's worked examples have to be valid in the target database.

    An example is the strongest signal in a prompt -- it is the model's
    template for what a correct answer looks like here. Showing a SQL Server
    prompt `LIMIT 5` does not merely fail to help; it teaches syntax the
    database will reject, and every rejection then costs a self-correction
    round-trip to undo.
    """

    @staticmethod
    def _rendered(dialect: str) -> str:
        from app.ai.prompts.templates import render_few_shot_examples

        return render_few_shot_examples(dialect)

    def test_limit_dialects_are_shown_limit(self):
        for name in ("postgresql", "mysql"):
            assert "LIMIT 5" in self._rendered(name)

    def test_sqlserver_is_shown_top_not_limit(self):
        rendered = self._rendered("mssql")
        assert "TOP (5)" in rendered
        assert "LIMIT" not in rendered

    def test_oracle_is_shown_fetch_first_not_limit(self):
        rendered = self._rendered("oracle")
        assert "FETCH FIRST 5 ROWS ONLY" in rendered
        assert "LIMIT" not in rendered

    def test_an_unlisted_dialect_gets_ansi_rather_than_limit(self):
        """
        The fallback has to be the one that is wrong least often. LIMIT is
        absent from the SQL standard; FETCH FIRST is in SQL:2008.
        """
        rendered = self._rendered("something-else")
        assert "FETCH FIRST 5 ROWS ONLY" in rendered
        assert "LIMIT" not in rendered

    def test_the_dialect_neutral_examples_are_unchanged_everywhere(self):
        for name in SUPPORTED_NAMES:
            rendered = self._rendered(name)
            assert "SELECT COUNT(*) AS customer_count FROM customers;" in rendered
            # The "decline rather than guess" example matters on every
            # dialect: it is what stops the model inventing tables.
            assert '"sql": ""' in rendered
            # And every example carries the answer/sql_explanation split --
            # a model shown one sentence for both readers collapses them.
            assert '"answer"' in rendered and '"sql_explanation"' in rendered


class TestConnectArgs:
    def test_libpq_style_drivers_use_connect_timeout(self):
        for name in ("postgresql", "mysql"):
            assert get_dialect(name).connect_args(connect_timeout_seconds=5) == {
                "connect_timeout": 5
            }

    def test_pyodbc_uses_timeout_not_connect_timeout(self):
        """
        pyodbc rejects `connect_timeout` outright rather than ignoring it,
        so hardcoding libpq's spelling meant SQL Server could not connect at
        all.
        """
        assert get_dialect("mssql").connect_args(connect_timeout_seconds=5) == {"timeout": 5}

    def test_oracle_uses_its_own_tcp_connect_timeout(self):
        assert get_dialect("oracle").connect_args(connect_timeout_seconds=5) == {
            "tcp_connect_timeout": 5
        }

    @pytest.mark.parametrize("name", SUPPORTED_NAMES)
    def test_every_dialect_bounds_the_connect_attempt(self, name):
        """
        Each driver spells this differently and none of them default to a
        bound. A host that drops packets rather than refusing them would
        otherwise hang the request until the OS gave up.
        """
        assert get_dialect(name).connect_args(connect_timeout_seconds=5) != {}
