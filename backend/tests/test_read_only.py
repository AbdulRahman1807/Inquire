"""
tests/test_read_only.py

A read must not be able to change anything, whatever the SQL says.

Every test here checks the state of a real PostgreSQL afterwards, not just
the error that came back: a refusal that arrives after the rows are gone is
not a refusal. MySQL's half is in tests/test_dialect_mysql.py.
"""

import pytest
from sqlalchemy import create_engine, text

from app.models.audit_log import AuditLog
from app.runtime.classifier import StatementType, classify
from app.runtime.exceptions import (
    DatabasePermissionError,
    ReadOnlyViolationError,
    SyntaxExecutionError,
    UnsupportedOperationError,
)
from app.runtime.executor import SQLExecutor
from tests.grants import grant_tables

# sqlparse reads \' as an escaped quote and sees one harmless string.
# PostgreSQL ends the string at that quote and sees several statements, the
# first of which ends the transaction. The two forms differ only in whether
# they have to close the pagination subquery first.
_HIDDEN_DELETE = r"SELECT '\'; COMMIT; DELETE FROM ro_probe; --'"
_HIDDEN_DELETE_IN_SUBQUERY = (
    r"SELECT '\') x; COMMIT; DELETE FROM ro_probe; SELECT * FROM (SELECT 1 --'"
)


@pytest.fixture()
def probe(target_db_params):
    p = target_db_params
    engine = create_engine(
        f"postgresql+psycopg://{p['username']}:{p['password']}@{p['host']}:{p['port']}/{p['database']}"
    )
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS ro_probe"))
        conn.execute(text("DROP SEQUENCE IF EXISTS ro_probe_seq"))
        conn.execute(text("CREATE TABLE ro_probe AS SELECT g AS id, 'a' AS note FROM generate_series(1, 5) g"))
        conn.execute(text("CREATE SEQUENCE ro_probe_seq"))
    yield engine
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE ro_probe"))
        conn.execute(text("DROP SEQUENCE ro_probe_seq"))
    engine.dispose()


def _rows(engine) -> int:
    with engine.connect() as conn:
        return conn.execute(text("SELECT count(*) FROM ro_probe WHERE note = 'a'")).scalar()


def _sequence(engine) -> int:
    with engine.connect() as conn:
        return conn.execute(text("SELECT last_value FROM ro_probe_seq")).scalar()


def _select(engine, sql):
    return SQLExecutor().execute(
        engine, sql, statement_type=StatementType.SELECT, timeout_seconds=10, max_rows=10
    )


class TestSelectCannotChangeAnything:
    def test_an_ordinary_select_still_works(self, probe):
        assert _select(probe, "SELECT id FROM ro_probe ORDER BY id").rows[0] == {"id": 1}

    def test_a_function_with_side_effects_is_refused(self, probe):
        with pytest.raises(ReadOnlyViolationError, match="read-only"):
            _select(probe, "SELECT setval('ro_probe_seq', 99)")
        assert _sequence(probe) == 1

    def test_the_statement_cannot_switch_read_only_off(self, probe):
        with pytest.raises(Exception):
            _select(
                probe,
                "SELECT set_config('transaction_read_only', 'off', true), nextval('ro_probe_seq')",
            )
        assert _sequence(probe) == 1

    def test_a_hidden_second_statement_is_refused(self, probe):
        assert classify(_HIDDEN_DELETE_IN_SUBQUERY) is StatementType.SELECT
        with pytest.raises(SyntaxExecutionError):
            _select(probe, _HIDDEN_DELETE_IN_SUBQUERY)
        assert _rows(probe) == 5


class TestTheDatabasesOwnRefusal:
    def test_it_is_reported_as_permission_not_syntax(self, probe):
        role = "ro_probe_nobody"
        with probe.begin() as conn:
            conn.execute(text(f"DROP ROLE IF EXISTS {role}"))
            conn.execute(text(f"CREATE ROLE {role}"))
        limited = create_engine(
            probe.url, connect_args={"options": f"-c role={role}"}
        )
        try:
            with pytest.raises(DatabasePermissionError, match="isn't allowed"):
                _select(limited, "SELECT * FROM ro_probe")
        finally:
            limited.dispose()
            with probe.begin() as conn:
                conn.execute(text(f"DROP ROLE {role}"))


class TestWritesAreOneStatementToo:
    """The same trick would commit a preview, or widen a confirmed write."""

    _SQL = r"UPDATE ro_probe SET note = '\'; COMMIT; DELETE FROM ro_probe; --'"

    def test_preview(self, probe):
        result = SQLExecutor().preview(
            probe, self._SQL, statement_type=StatementType.UPDATE, timeout_seconds=10
        )
        assert result.error is not None
        assert _rows(probe) == 5

    def test_execute(self, probe):
        with pytest.raises(SyntaxExecutionError):
            SQLExecutor().execute(
                probe,
                self._SQL,
                statement_type=StatementType.UPDATE,
                timeout_seconds=10,
                max_rows=10,
            )
        assert _rows(probe) == 5


class TestExplainCannotChangeAnything:
    def test_analyze_of_a_write_is_refused(self, probe):
        with pytest.raises(ReadOnlyViolationError):
            SQLExecutor().explain(
                probe, "DELETE FROM ro_probe", analyze=True, timeout_seconds=10
            )
        assert _rows(probe) == 5

    def test_the_plan_of_a_write_is_still_available(self, probe):
        result = SQLExecutor().explain(
            probe, "DELETE FROM ro_probe", analyze=False, timeout_seconds=10
        )
        assert result.plan_rows
        assert _rows(probe) == 5

    def test_analyze_of_a_read_still_works(self, probe):
        assert SQLExecutor().explain(
            probe, "SELECT * FROM ro_probe", analyze=True, timeout_seconds=10
        ).plan_rows

    @pytest.mark.parametrize("analyze", [True, False])
    def test_a_hidden_second_statement_is_refused(self, probe, analyze):
        with pytest.raises(SyntaxExecutionError):
            SQLExecutor().explain(probe, _HIDDEN_DELETE, analyze=analyze, timeout_seconds=10)
        assert _rows(probe) == 5


class TestThroughTheAPI:
    @pytest.fixture()
    def conn_id(self, client, superuser, auth_header, target_db_params):
        return client.post(
            "/connections",
            json={"name": "ro-probe", "dialect": "postgresql", **target_db_params},
            headers=auth_header(superuser),
        ).json()["id"]

    def test_a_select_only_user_cannot_delete_with_a_disguised_select(
        self, client, conn_id, make_role, make_user, auth_header, probe
    ):
        user = make_user(roles=[make_role(permission_codes=["execution:select"])])
        grant_tables(user, conn_id)
        response = client.post(
            f"/connections/{conn_id}/execute",
            json={"sql_generation_result": {"sql": _HIDDEN_DELETE_IN_SUBQUERY}},
            headers=auth_header(user),
        )
        assert _rows(probe) == 5
        assert response.status_code == 400

    def test_explain_is_audited_whether_it_ran_or_was_blocked(
        self, client, conn_id, make_role, make_user, auth_header, probe, db_session
    ):
        user = make_user(roles=[make_role(permission_codes=["execution:explain"])])
        grant_tables(user, conn_id)

        def explain(sql):
            return client.post(
                f"/connections/{conn_id}/explain",
                json={"sql_generation_result": {"sql": sql}, "analyze": True},
                headers=auth_header(user),
            )

        assert explain("SELECT * FROM ro_probe").status_code == 200
        blocked = explain("DELETE FROM ro_probe")
        assert blocked.status_code == 400
        assert "read-only" in blocked.json()["detail"]
        assert _rows(probe) == 5

        events = (
            db_session.query(AuditLog)
            .filter(AuditLog.event_type == "SQL_EXPLAINED", AuditLog.actor_id == user.id)
            .all()
        )
        assert {str(e.resource_id) for e in events} == {conn_id}
        by_type = {e.event_metadata["statement_type"]: e.event_metadata for e in events}
        assert by_type["SELECT"] == {
            "sql": "SELECT * FROM ro_probe",
            "statement_type": "SELECT",
            "analyze": True,
            "status": "success",
            "error": None,
        }
        assert by_type["DELETE"]["status"] == "error"
        assert "read-only" in by_type["DELETE"]["error"]

    def test_explain_on_an_unsupported_database_is_not_audited_as_a_success(
        self, client, conn_id, superuser, auth_header, db_session, monkeypatch
    ):
        def unsupported(*args, **kwargs):
            raise UnsupportedOperationError("EXPLAIN is not available for 'mssql' connections.")

        monkeypatch.setattr(SQLExecutor, "explain", unsupported)
        client.post(
            f"/connections/{conn_id}/explain",
            json={"sql_generation_result": {"sql": "SELECT 1"}},
            headers=auth_header(superuser),
        )
        event = (
            db_session.query(AuditLog)
            .filter(AuditLog.event_type == "SQL_EXPLAINED", AuditLog.actor_id == superuser.id)
            .one()
        )
        assert event.event_metadata["status"] == "error"
        assert "not available" in event.event_metadata["error"]
