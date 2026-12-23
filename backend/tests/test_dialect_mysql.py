"""
tests/test_dialect_mysql.py

Verifies MySQL's declared capabilities against a real MySQL server.

tests/test_dialects.py asserts what each dialect *claims*. This file asserts
whether those claims are *true*, which is a different question and the only
one that makes "we support MySQL" mean anything. A capability read out of
documentation and typed into a dataclass is a hypothesis.

The negative claims are the important half. It is easy to write a test
showing a SELECT gets cut off after its timeout; the claims that actually
constrain how this system may be used are:

  - MySQL's timeout does NOT stop a runaway write   (TimeoutScope.SELECT_ONLY)
  - a MyISAM table does NOT roll back                (transactional_preview=False)

Both are asserted below by demonstrating the failure, so that if a future
MySQL release changes either, this suite says so instead of quietly leaving
a capability under-declared -- or worse, tempting someone to widen it on the
strength of a passing InnoDB test alone.

Skips entirely when no MySQL is reachable; see the mysql_engine fixture. A
skipped run leaves MySQL's row in the support table unverified, and the skip
message says so.
"""

import uuid
from unittest.mock import MagicMock

import pytest
from sqlalchemy import event, text

from app.runtime.classifier import StatementType, classify
from app.runtime.dialects import TimeoutScope, get_dialect
from app.runtime.exceptions import (
    DatabasePermissionError,
    ExecutionTimeoutError,
    ReadOnlyViolationError,
    SyntaxExecutionError,
)
from app.runtime.executor import SQLExecutor
from tests.grants import grant_tables

pytestmark = pytest.mark.mysql

DIALECT = get_dialect("mysql")


@pytest.fixture()
def clean_customers(mysql_schema):
    """A known-empty customers table per test."""
    with mysql_schema.begin() as conn:
        conn.execute(text("DELETE FROM orders"))
        conn.execute(text("DELETE FROM customers"))
    return mysql_schema


def _seed(engine, count: int) -> None:
    with engine.begin() as conn:
        for n in range(count):
            conn.execute(
                text("INSERT INTO customers (email, name) VALUES (:e, :n)"),
                {"e": f"{uuid.uuid4().hex[:12]}@example.com", "n": f"Customer {n}"},
            )


class TestMySQLIsActuallyReachable:
    def test_server_identifies_itself(self, mysql_engine):
        """
        Guards against the whole file passing vacuously. Everything below
        depends on this being a real MySQL, not a skip that slipped through.
        """
        with mysql_engine.connect() as conn:
            version = conn.execute(text("SELECT VERSION()")).scalar()
        assert version
        assert mysql_engine.dialect.name == "mysql"


class TestMySQLExecution:
    def test_select_runs_and_paginates(self, clean_customers):
        _seed(clean_customers, 5)

        result = SQLExecutor().execute(
            clean_customers,
            "SELECT id, name FROM customers ORDER BY id",
            statement_type=StatementType.SELECT,
            timeout_seconds=10,
            max_rows=100,
            limit=3,
            offset=0,
        )

        assert len(result.rows) == 3
        assert result.columns == ["id", "name"]
        # A 4th row existed, so the caller is told the result was cut short.
        assert result.truncated is True

    def test_offset_skips_rows(self, clean_customers):
        _seed(clean_customers, 5)

        page1 = SQLExecutor().execute(
            clean_customers,
            "SELECT id FROM customers ORDER BY id",
            statement_type=StatementType.SELECT,
            timeout_seconds=10,
            max_rows=100,
            limit=2,
            offset=0,
        )
        page2 = SQLExecutor().execute(
            clean_customers,
            "SELECT id FROM customers ORDER BY id",
            statement_type=StatementType.SELECT,
            timeout_seconds=10,
            max_rows=100,
            limit=2,
            offset=2,
        )

        assert [r["id"] for r in page1.rows] != [r["id"] for r in page2.rows]

    def test_trailing_comment_survives_the_wrap(self, clean_customers):
        """
        The regression that motivated the subquery wrapper in the first
        place, re-checked on MySQL: a `-- comment` on the last line must not
        swallow the closing paren and the LIMIT.
        """
        _seed(clean_customers, 2)

        result = SQLExecutor().execute(
            clean_customers,
            "SELECT id FROM customers -- every customer",
            statement_type=StatementType.SELECT,
            timeout_seconds=10,
            max_rows=100,
        )
        assert len(result.rows) == 2

    def test_percent_in_a_like_pattern_survives(self, clean_customers):
        """pymysql reads a bare '%' as a placeholder, same as psycopg."""
        with clean_customers.begin() as conn:
            conn.execute(
                text("INSERT INTO customers (email, name) VALUES (:e, :n)"),
                {"e": "pct@example.com", "n": "DROP THE BASS"},
            )

        result = SQLExecutor().execute(
            clean_customers,
            "SELECT name FROM customers WHERE name LIKE '%DROP%'",
            statement_type=StatementType.SELECT,
            timeout_seconds=10,
            max_rows=100,
        )
        assert len(result.rows) == 1


class TestMySQLTimeoutBoundsReads:
    def test_a_slow_select_is_cut_off(self, mysql_schema):
        """
        Proves apply_timeout and map_error together: the SELECT must be
        stopped by the server, and the resulting error must arrive as
        ExecutionTimeoutError rather than falling through to
        DatabaseUnavailableError.
        """
        with pytest.raises(ExecutionTimeoutError):
            SQLExecutor().execute(
                mysql_schema,
                "SELECT SLEEP(5)",
                statement_type=StatementType.SELECT,
                timeout_seconds=1,
                max_rows=100,
            )

    def test_a_fast_select_is_unaffected(self, mysql_schema):
        result = SQLExecutor().execute(
            mysql_schema,
            "SELECT 1 AS one",
            statement_type=StatementType.SELECT,
            timeout_seconds=5,
            max_rows=100,
        )
        assert result.rows == [{"one": 1}]


class TestMySQLTimeoutDoesNotBoundWrites:
    """
    The declared limitation, demonstrated rather than assumed.

    This is the test that justifies TimeoutScope.SELECT_ONLY and
    capabilities.bounds_writes being False, and therefore the reason a
    MySQL connection cannot offer the same runaway-write protection as a
    PostgreSQL one. If MySQL ever gains a real statement timeout for writes,
    this test fails and the capability should be widened -- deliberately, on
    the strength of that evidence.
    """

    def test_declared_scope_is_select_only(self):
        assert DIALECT.capabilities.timeout_scope is TimeoutScope.SELECT_ONLY
        assert DIALECT.capabilities.bounds_writes is False

    def test_a_slow_write_runs_past_its_timeout(self, clean_customers):
        _seed(clean_customers, 1)

        # max_execution_time is 1s here. This UPDATE takes ~3s. On
        # PostgreSQL the equivalent would be cancelled; on MySQL it
        # completes, because the server applies the limit to read-only
        # SELECTs only.
        result = SQLExecutor().execute(
            clean_customers,
            "UPDATE customers SET name = CONCAT(name, IF(SLEEP(3), '', '!'))",
            statement_type=StatementType.UPDATE,
            timeout_seconds=1,
            max_rows=100,
        )

        assert result.rows_affected == 1
        assert result.execution_time_ms > 1000, (
            "The write finished within its timeout, so this test proved nothing. "
            "If MySQL now bounds writes, widen MySQLDialect.capabilities."
        )


class TestMySQLRollbackAndPreview:
    """
    Preview on MySQL is decided per table, not per dialect.

    preview() runs a real write and relies on the rollback undoing it. On
    InnoDB that holds; on MyISAM it silently does not. Neither a blanket yes
    nor a blanket no is right, so MySQLDialect.preview_blocker asks the
    server which engine the target table uses, and fails closed on any
    uncertainty.
    """

    def test_innodb_does_roll_back(self, clean_customers):
        """The premise the whole feature rests on, checked directly."""
        _seed(clean_customers, 2)

        with clean_customers.connect() as conn:
            transaction = conn.begin()
            conn.exec_driver_sql("DELETE FROM customers")
            assert conn.exec_driver_sql("SELECT COUNT(*) FROM customers").scalar() == 0
            transaction.rollback()

        with clean_customers.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM customers")).scalar() == 2

    def test_myisam_does_not_roll_back(self, mysql_schema):
        """
        The counter-premise, checked just as directly. Everything about
        preview_blocker is unnecessary if this ever stops being true, and
        wrong if it stops being true silently.
        """
        with mysql_schema.begin() as conn:
            conn.execute(text("DELETE FROM legacy_log"))
            conn.execute(text("INSERT INTO legacy_log (note) VALUES ('keep me')"))

        with mysql_schema.connect() as conn:
            transaction = conn.begin()
            conn.exec_driver_sql("DELETE FROM legacy_log")
            transaction.rollback()

        with mysql_schema.connect() as conn:
            surviving = conn.execute(text("SELECT COUNT(*) FROM legacy_log")).scalar()

        assert surviving == 0, (
            "MyISAM rolled back, which contradicts the documented behaviour "
            "MySQLDialect.preview_blocker is based on. Re-examine it."
        )

    def test_preview_counts_rows_on_an_innodb_table(self, clean_customers):
        _seed(clean_customers, 3)

        result = SQLExecutor().preview(
            clean_customers,
            "DELETE FROM customers",
            statement_type=StatementType.DELETE,
            timeout_seconds=10,
        )

        assert result.counted is True
        assert result.rows_affected == 3
        assert result.target_table == "customers"
        assert result.unavailable_reason is None

        # And measuring it did not apply it.
        with clean_customers.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM customers")).scalar() == 3

    def test_preview_refuses_a_myisam_table_without_touching_it(self, mysql_schema):
        """
        The case that would otherwise delete the user's rows while telling
        them how many it "would" delete.
        """
        with mysql_schema.begin() as conn:
            conn.execute(text("DELETE FROM legacy_log"))
            conn.execute(text("INSERT INTO legacy_log (note) VALUES ('keep me')"))

        result = SQLExecutor().preview(
            mysql_schema,
            "DELETE FROM legacy_log",
            statement_type=StatementType.DELETE,
            timeout_seconds=10,
        )

        assert result.counted is False
        assert result.unavailable_reason is not None
        assert "MyISAM" in result.unavailable_reason

        # The row is still there, which is the entire point.
        with mysql_schema.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM legacy_log")).scalar() == 1

    @pytest.mark.parametrize(
        "sql",
        [
            "WITH c AS (SELECT id FROM customers) DELETE FROM legacy_log WHERE id IN (SELECT id FROM c)",
            "UPDATE customers c JOIN legacy_log l ON l.id = c.id SET l.note = 'changed'",
            "UPDATE customers, legacy_log SET legacy_log.note = 'changed'",
            "DELETE legacy_log FROM customers JOIN legacy_log ON legacy_log.id = customers.id",
        ],
    )
    def test_preview_refuses_when_any_table_does_not_roll_back(self, clean_customers, sql):
        """An InnoDB table named first must not vouch for the MyISAM one being changed."""
        _seed(clean_customers, 1)
        with clean_customers.begin() as conn:
            conn.execute(text("DELETE FROM legacy_log"))
            conn.execute(
                text("INSERT INTO legacy_log (id, note) SELECT id, 'keep me' FROM customers")
            )

        result = SQLExecutor().preview(
            clean_customers, sql, statement_type=classify(sql), timeout_seconds=10
        )

        assert result.counted is False
        assert "MyISAM" in result.unavailable_reason
        with clean_customers.connect() as conn:
            assert conn.execute(text("SELECT note FROM legacy_log")).scalars().all() == ["keep me"]

    def test_preview_still_works_for_a_join_that_rolls_back(
        self, clean_customers, mysql_target_db_params
    ):
        """And for a name given with its database, which is how the model writes them."""
        _seed(clean_customers, 2)
        database = mysql_target_db_params["database"]
        for sql in (
            "UPDATE customers c LEFT JOIN orders o ON o.customer_id = c.id SET c.name = 'x'",
            f"DELETE FROM `{database}`.`customers`",
        ):
            result = SQLExecutor().preview(
                clean_customers, sql, statement_type=classify(sql), timeout_seconds=10
            )
            assert result.unavailable_reason is None and result.error is None
            assert result.rows_affected == 2
        with clean_customers.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM customers")).scalar() == 2

    def test_preview_refuses_a_table_with_a_trigger(self):
        """
        Simulated: creating a trigger takes SUPER on a server with binary
        logging on. The real query is run by every other preview test here.
        """
        conn = MagicMock()
        conn.execute.return_value.scalars.return_value.all.return_value = ["InnoDB"]
        conn.execute.return_value.scalar.return_value = 1
        assert "trigger" in DIALECT.preview_blocker(conn, sql="DELETE FROM customers")

    def test_preview_refuses_when_the_tables_are_unknown(self, mysql_schema):
        """
        Preview must not treat "I could not tell" as "go ahead" -- it cannot
        check an engine it cannot name.
        """
        with mysql_schema.connect() as conn:
            assert DIALECT.preview_blocker(conn, sql="DELETE /* x */ FROM customers") is not None

    def test_preview_does_not_mistake_another_databases_table_for_a_local_one(self, clean_customers):
        """elsewhere.customers does not exist, though customers here does."""
        _seed(clean_customers, 1)
        result = SQLExecutor().preview(
            clean_customers,
            "DELETE FROM elsewhere.customers",
            statement_type=StatementType.DELETE,
            timeout_seconds=10,
        )
        assert result.unavailable_reason is not None

    def test_the_databases_own_refusal_is_reported_as_permission(self, mysql_schema):
        with pytest.raises(DatabasePermissionError) as refused:
            SQLExecutor().execute(
                mysql_schema,
                "SELECT * FROM mysql.user",
                statement_type=StatementType.SELECT,
                timeout_seconds=10,
                max_rows=10,
            )
        # MySQL's own text names the login and the host it came from.
        assert "@" not in str(refused.value)

    def test_preview_refuses_a_table_that_does_not_exist(self, mysql_schema):
        with mysql_schema.connect() as conn:
            blocker = DIALECT.preview_blocker(conn, sql="DELETE FROM no_such_table_here")
        assert blocker is not None


class TestMySQLReadsAreReadOnly:
    @staticmethod
    def _count(engine) -> int:
        with engine.connect() as conn:
            return conn.execute(text("SELECT COUNT(*) FROM customers")).scalar()

    def test_a_select_runs_inside_a_read_only_transaction(self, clean_customers):
        """
        The other half of the test below, which shows what that transaction
        refuses. Proving both at once needs a stored function that writes,
        and creating one takes SUPER on a server with binary logging on.
        """
        sent = []

        def record(conn, cursor, statement, *args):
            sent.append(statement)

        event.listen(clean_customers, "before_cursor_execute", record)
        try:
            SQLExecutor().execute(
                clean_customers,
                "SELECT id FROM customers",
                statement_type=StatementType.SELECT,
                timeout_seconds=10,
                max_rows=10,
            )
        finally:
            event.remove(clean_customers, "before_cursor_execute", record)
        assert sent[-2] == "START TRANSACTION READ ONLY"
        assert "SELECT id FROM customers" in sent[-1]

    @pytest.mark.parametrize("table", ["customers", "legacy_log"])
    def test_the_transaction_itself_refuses_writes(self, clean_customers, table):
        """legacy_log is MyISAM, which ignores rollback but not this."""
        with clean_customers.connect() as conn:
            DIALECT.begin_read_only(conn)
            with pytest.raises(Exception) as caught:
                conn.exec_driver_sql(f"DELETE FROM {table}")
        assert isinstance(DIALECT.map_error(caught.value, ""), ReadOnlyViolationError)

    def test_a_second_statement_is_refused(self, clean_customers):
        _seed(clean_customers, 3)
        with pytest.raises(SyntaxExecutionError):
            SQLExecutor().explain(
                clean_customers,
                "SELECT 1; DELETE FROM customers",
                analyze=False,
                timeout_seconds=10,
            )
        assert self._count(clean_customers) == 3

    @pytest.mark.parametrize("analyze", [True, False])
    def test_explain_refuses_a_write(self, clean_customers, analyze):
        """
        Unlike PostgreSQL, MySQL refuses the plan of a write as well. Kept,
        because it can evaluate parts of a statement while planning it. The
        multi-table form is the one EXPLAIN ANALYZE would really run.
        """
        _seed(clean_customers, 3)
        with pytest.raises(ReadOnlyViolationError, match="read-only"):
            SQLExecutor().explain(
                clean_customers,
                "DELETE c FROM customers c LEFT JOIN orders o ON o.customer_id = c.id",
                analyze=analyze,
                timeout_seconds=10,
            )
        assert self._count(clean_customers) == 3


class TestMySQLLockContention:
    """
    Real contention against the real server, because a mock is what let this
    stay broken.

    A lock wait reported as "the target database may be unavailable" sends an
    operator to check the network for a row another transaction happened to
    be holding. On a plant database with concurrent writers that is a routine
    event, not an outage.
    """

    def test_a_lock_wait_is_reported_as_contention_not_an_outage(
        self, mysql_target_db_params, clean_customers
    ):
        from sqlalchemy import create_engine

        from app.runtime.exceptions import DatabaseUnavailableError, LockContentionError

        _seed(clean_customers, 1)

        holder = clean_customers.connect()
        holding = holder.begin()
        holder.execute(text("SELECT * FROM customers FOR UPDATE"))
        try:
            p = mysql_target_db_params
            blocked = create_engine(
                f"mysql+pymysql://{p['username']}:{p['password']}"
                f"@{p['host']}:{p['port']}/{p['database']}",
                connect_args={"init_command": "SET SESSION innodb_lock_wait_timeout=1"},
            )
            try:
                with pytest.raises(LockContentionError) as excinfo:
                    SQLExecutor().execute(
                        blocked,
                        "UPDATE customers SET name = 'contended'",
                        statement_type=StatementType.UPDATE,
                        timeout_seconds=30,
                        max_rows=10,
                    )
                assert not isinstance(excinfo.value, DatabaseUnavailableError)
                assert "try again" in str(excinfo.value).lower()
            finally:
                blocked.dispose()
        finally:
            holding.rollback()
            holder.close()


class TestMySQLEndToEnd:
    """
    The whole product against MySQL, through the HTTP API.

    Everything above tests one layer against a real server. This tests that
    they compose: create a connection, discover its schema, ask a question
    in English, and get rows back -- which is what "MySQL is supported"
    means to someone using this, as opposed to someone reading the dialect
    registry.
    """

    @staticmethod
    def _connect(client, auth_header, user, superuser, params, fake_llm_server):
        conn_id = client.post(
            "/connections",
            json={
                "name": f"mysql-{uuid.uuid4().hex[:10]}",
                "dialect": "mysql",
                "host": params["host"],
                "port": params["port"],
                "database": params["database"],
                "username": params["username"],
                "password": params["password"],
            },
            headers=auth_header(user),
        ).json()["id"]

        refresh = client.post(f"/connections/{conn_id}/refresh", headers=auth_header(user))
        assert refresh.status_code == 200, refresh.text
        grant_tables(user, conn_id)

        client.post(
            "/ai/providers",
            json={
                "name": f"provider-{uuid.uuid4().hex[:10]}",
                "provider_type": "openai_compatible",
                "base_url": fake_llm_server["base_url"],
                "model": "gpt-4.1",
                "is_active": True,
            },
            headers=auth_header(superuser),
        )
        return conn_id

    def test_a_role_limited_to_one_table_can_use_only_that_table(
        self,
        client,
        superuser,
        make_role,
        make_user,
        auth_header,
        mysql_target_db_params,
        mysql_schema,
        fake_llm_server,
    ):
        conn_id = self._connect(
            client, auth_header, superuser, superuser, mysql_target_db_params, fake_llm_server
        )
        database = mysql_target_db_params["database"]
        role = make_role(permission_codes=["execution:select"])
        granted = client.put(
            f"/roles/{role.id}/table-access/{conn_id}",
            json={"tables": [{"schema_name": database, "table_name": "customers"}]},
            headers=auth_header(superuser),
        )
        assert granted.status_code == 200, granted.text
        user = make_user(roles=[role])

        def run(sql):
            return client.post(
                f"/connections/{conn_id}/execute",
                json={"sql_generation_result": {"sql": sql}},
                headers=auth_header(user),
            ).status_code

        assert run("SELECT * FROM customers") == 200
        assert run(f"SELECT * FROM `{database}`.`customers`") == 200
        assert run("SELECT * FROM orders") == 403
        assert run("SELECT * FROM customers JOIN orders ON orders.customer_id = customers.id") == 403
        assert run("SELECT * FROM mysql.user") == 403
        assert run("SELECT 1 /*! UNION SELECT total FROM orders */") == 403

    def test_a_question_in_english_returns_rows_from_mysql(
        self,
        client,
        ai_user,
        superuser,
        auth_header,
        mysql_target_db_params,
        mysql_schema,
        fake_llm_server,
        clean_customers,
    ):
        import json

        _seed(clean_customers, 3)
        conn_id = self._connect(
            client, auth_header, ai_user, superuser, mysql_target_db_params, fake_llm_server
        )

        fake_llm_server["state"].response_content = json.dumps(
            {"sql": "SELECT id, name FROM customers", "explanation": "Lists all customers."}
        )

        body = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show me all customers."},
            headers=auth_header(ai_user),
        ).json()

        assert body["status"] == "executed"
        assert body["statement_type"] == "SELECT"
        assert body["execution"]["success"] is True
        assert body["execution"]["rows_affected"] == 3

    def test_the_schema_reaches_the_prompt(
        self,
        client,
        ai_user,
        superuser,
        auth_header,
        mysql_target_db_params,
        mysql_schema,
        fake_llm_server,
    ):
        """
        Discovery is only useful if what it found is what the model is told.
        Asserted against the prompt actually sent over HTTP.
        """
        import json

        conn_id = self._connect(
            client, auth_header, ai_user, superuser, mysql_target_db_params, fake_llm_server
        )
        fake_llm_server["state"].response_content = json.dumps(
            {"sql": "SELECT 1 AS one", "explanation": "Trivial."}
        )
        fake_llm_server["state"].request_bodies = []

        client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Anything."},
            headers=auth_header(ai_user),
        )

        prompt = json.dumps(fake_llm_server["state"].request_bodies[0])
        assert "customers" in prompt
        assert "orders" in prompt
        # The dialect is named, so the model knows which SQL to write.
        assert "mysql" in prompt.lower()

    def test_a_write_is_confirmed_with_a_row_count_from_mysql(
        self,
        client,
        ai_user,
        superuser,
        auth_header,
        mysql_target_db_params,
        mysql_schema,
        fake_llm_server,
        clean_customers,
    ):
        """
        The full confirmation experience on MySQL: the gate *and* the number.

        The row count is the only part of a confirmation a non-technical
        user can act on -- showing them SQL asks them to approve something
        they were hired not to be able to read. Getting it on MySQL is what
        makes this dialect equivalent to PostgreSQL for the part of the
        brief that matters most.
        """
        import json

        conn_id = self._connect(
            client, auth_header, ai_user, superuser, mysql_target_db_params, fake_llm_server
        )
        _seed(clean_customers, 2)

        fake_llm_server["state"].response_content = json.dumps(
            {"sql": "DELETE FROM customers", "explanation": "Removes every customer."}
        )

        deferred = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Remove all the customers."},
            headers=auth_header(ai_user),
        ).json()

        assert deferred["status"] == "confirmation_required"
        assert deferred["preview"]["counted"] is True
        assert deferred["preview"]["rows_affected"] == 2
        assert deferred["preview"]["summary"] == "This will remove 2 rows from customers."

        # Measuring it did not apply it -- confirming is still a real decision.
        with clean_customers.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM customers")).scalar() == 2

        confirmed = client.post(
            f"/ai/chat/{deferred['message_id']}/confirm", headers=auth_header(ai_user)
        ).json()
        assert confirmed["status"] == "executed"
        assert confirmed["execution"]["rows_affected"] == 2

        with clean_customers.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM customers")).scalar() == 0

    def test_a_myisam_write_loses_the_count_but_keeps_the_gate(
        self,
        client,
        ai_user,
        superuser,
        auth_header,
        mysql_target_db_params,
        mysql_schema,
        fake_llm_server,
    ):
        """
        The degradation, end to end, and the point of the capability model.

        A MyISAM table cannot be previewed, so the user is not shown a
        count. What they must still get is the confirmation step itself.
        Losing the preview must never quietly cost them the gate as well.
        """
        import json

        conn_id = self._connect(
            client, auth_header, ai_user, superuser, mysql_target_db_params, fake_llm_server
        )
        with mysql_schema.begin() as conn:
            conn.execute(text("DELETE FROM legacy_log"))
            conn.execute(text("INSERT INTO legacy_log (note) VALUES ('keep me')"))

        fake_llm_server["state"].response_content = json.dumps(
            {"sql": "DELETE FROM legacy_log", "explanation": "Clears the log."}
        )

        deferred = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Clear the log."},
            headers=auth_header(ai_user),
        ).json()

        assert deferred["status"] == "confirmation_required"
        assert deferred["preview"]["counted"] is False
        assert deferred["preview"]["unavailable_reason"] is not None

        # Not previewed means not touched.
        with mysql_schema.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM legacy_log")).scalar() == 1


class TestMySQLDiscovery:
    def test_schema_discovery_finds_the_scratch_tables(self, mysql_target_db_params, mysql_schema):
        """
        The connector layer against a real MySQL, including the override
        that stops discovery walking every sibling database on the server.
        """
        from app.connectors.base import ConnectionParams
        from app.connectors.registry import get_connector
        from app.models.database_connection import DatabaseDialect

        connector = get_connector(
            DatabaseDialect.MYSQL, ConnectionParams(**mysql_target_db_params)
        )
        metadata = connector.discover_schema()

        table_names = {t.name for s in metadata.schemas for t in s.tables}
        assert {"customers", "orders"} <= table_names

        # Scoped to this connection's own database, not every database the
        # credentials can see.
        assert {s.name for s in metadata.schemas} == {mysql_target_db_params["database"]}

    def test_a_broken_view_does_not_stop_discovery(
        self, mysql_engine, mysql_target_db_params, mysql_schema
    ):
        from app.connectors.base import ConnectionParams
        from app.connectors.registry import get_connector
        from app.models.database_connection import DatabaseDialect

        try:
            with mysql_engine.begin() as conn:
                conn.execute(text("CREATE TABLE view_source (id INT)"))
                conn.execute(text("CREATE VIEW good_view AS SELECT 1 AS n"))
                conn.execute(text("CREATE VIEW broken_view AS SELECT id FROM view_source"))
                conn.execute(text("DROP TABLE view_source"))

            metadata = get_connector(
                DatabaseDialect.MYSQL, ConnectionParams(**mysql_target_db_params)
            ).discover_schema()

            [schema] = metadata.schemas
            assert set(schema.views) == {"good_view", "broken_view"}
            columns = {t.name: [c.name for c in t.columns] for t in schema.tables}
            assert columns["good_view"] == ["n"]
            assert "broken_view" not in columns
            assert "customers" in columns
        finally:
            with mysql_engine.begin() as conn:
                conn.execute(text("DROP VIEW IF EXISTS good_view, broken_view"))
                conn.execute(text("DROP TABLE IF EXISTS view_source"))

    def test_connection_test_reports_mysql(self, mysql_target_db_params, mysql_schema):
        from app.connectors.base import ConnectionParams
        from app.connectors.registry import get_connector
        from app.models.database_connection import DatabaseDialect

        connector = get_connector(
            DatabaseDialect.MYSQL, ConnectionParams(**mysql_target_db_params)
        )
        result = connector.test_connection()

        assert result.success is True
        assert result.dialect == "mysql"
