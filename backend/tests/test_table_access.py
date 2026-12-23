"""
Per-role table access: working out which tables a statement touches, and
refusing it everywhere SQL can run when one of them was not granted.
"""

import json
import uuid

import pytest
from sqlalchemy import create_engine, text

from app.models.audit_log import AuditLog
from app.models.database_connection import DatabaseDialect
from app.models.role_table_access import RoleTableAccess
from app.runtime.table_access import UncheckableSQLError, tables_touched
from tests.grants import grant_tables

PG = DatabaseDialect.POSTGRESQL
MY = DatabaseDialect.MYSQL


def _touched(sql, dialect=PG):
    return {str(ref) for ref in tables_touched(sql, dialect)}


class TestTablesTouched:
    @pytest.mark.parametrize(
        ("sql", "expected"),
        [
            ("SELECT 1", set()),
            ("SELECT * FROM a", {"a"}),
            ('SELECT * FROM Public.A JOIN "B" ON true', {"public.a", "B"}),
            ("SELECT * FROM a, b", {"a", "b"}),
            ("SELECT * FROM ONLY secret", {"secret"}),
            ("TABLE secret", {"secret"}),
            ("SELECT (SELECT x FROM secret)", {"secret"}),
            ("SELECT * FROM a WHERE EXISTS (SELECT 1 FROM secret)", {"a", "secret"}),
            ("SELECT * FROM a WHERE x IN (TABLE secret)", {"a", "secret"}),
            ("SELECT * FROM a, LATERAL (SELECT * FROM secret) q", {"a", "secret"}),
            ("SELECT * FROM a UNION SELECT * FROM secret", {"a", "secret"}),
            ("SELECT * FROM a ORDER BY (SELECT x FROM secret)", {"a", "secret"}),
            ("VALUES (1, (SELECT x FROM secret))", {"secret"}),
            ("INSERT INTO a (x) SELECT y FROM secret", {"a", "secret"}),
            ("INSERT INTO a (x) VALUES (1) RETURNING (SELECT y FROM secret)", {"a", "secret"}),
            ("UPDATE a SET x = s.y FROM secret s", {"a", "secret"}),
            ("DELETE FROM a USING secret s WHERE a.id = s.id", {"a", "secret"}),
            ("MERGE INTO a USING secret s ON a.id = s.id WHEN MATCHED THEN DELETE", {"a", "secret"}),
            ("SELECT * FROM pg_stats", {"pg_stats"}),
            ("SELECT * FROM information_schema.tables", {"information_schema.tables"}),
            # Only a column or a piece of text has the name.
            ("SELECT secret FROM a WHERE note = 'FROM secret' -- secret", {"a"}),
            ("SELECT * FROM a AS secret", {"a"}),
        ],
    )
    def test_finds_every_table(self, sql, expected):
        assert _touched(sql) == expected

    @pytest.mark.parametrize(
        ("sql", "expected"),
        [
            ("WITH t AS (SELECT * FROM a) SELECT * FROM t", {"a"}),
            ("WITH t AS (SELECT 1), u AS (SELECT * FROM t) SELECT * FROM u", set()),
            ("WITH RECURSIVE t(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM t) SELECT * FROM t", set()),
            # Each of these names a WITH query after a real table to hide it.
            ("WITH secret AS (SELECT * FROM secret) SELECT * FROM secret", {"secret"}),
            ("SELECT * FROM (WITH secret AS (SELECT 1) SELECT * FROM secret) x, secret", {"secret"}),
            ("WITH a AS (SELECT * FROM secret), secret AS (SELECT 1) SELECT * FROM a", {"secret"}),
            ("(WITH secret AS (SELECT 1) SELECT * FROM secret) UNION SELECT x FROM secret", {"secret"}),
            ('WITH "Secret" AS (SELECT 1) SELECT * FROM secret', {"secret"}),
            ("WITH secret AS (SELECT 1) SELECT * FROM public.secret", {"public.secret"}),
            ("WITH secret AS (SELECT 1) DELETE FROM secret", {"secret"}),
            ("WITH d AS (DELETE FROM secret RETURNING *) SELECT * FROM d", {"secret"}),
        ],
    )
    def test_a_with_query_does_not_hide_a_table_of_the_same_name(self, sql, expected):
        assert _touched(sql) == expected

    @pytest.mark.parametrize(
        "sql",
        [
            "SELECT query_to_xml('SELECT * FROM secret', true, true, '')",
            "SELECT table_to_xml('secret', true, true, '')",
            "SELECT * FROM ts_stat('SELECT x FROM secret')",
            "SELECT * FROM crosstab('SELECT * FROM secret') AS (a int)",
            "SELECT * FROM a CROSS JOIN some_function(1)",
            "SELECT pg_read_file('/etc/passwd')",
            "SELECT current_setting('x')",
            "SELECT \"query_to_xml\"('SELECT 1', true, true, '')",
            # Schema-qualified: could be anybody's "count".
            "SELECT other.count(x) FROM a",
            "SELECT * FROM other.unnest(1)",
            # sqlglot reads NVL as COALESCE; PostgreSQL would call a function
            # somebody wrote.
            "SELECT nvl(x, 1) FROM a",
            "SELECT * FROM ROWS FROM (generate_series(1, 2), evil(3)) x",
            # x.f is the call f(x) when x is a plain value.
            "SELECT ('SELECT x FROM secret'::text).ts_stat",
            "SELECT (q.a).ts_stat FROM (SELECT 'SELECT x FROM secret'::text AS a) q",
            "SELECT q.ts_stat FROM unnest(ARRAY['SELECT x FROM secret']) AS q",
            "SELECT q.ts_stat FROM unnest(ARRAY['SELECT x FROM secret']) AS q, (SELECT 1 AS ts_stat) q2",
            "SELECT unnest.ts_stat FROM unnest(ARRAY['SELECT x FROM secret'])",
            "SELECT ts_stat.ts_stat FROM unnest(ARRAY['SELECT x FROM secret']) AS ts_stat(a)",
            "SELECT ts_stat.ts_stat FROM json_array_elements_text('[]') AS ts_stat",
            "SELECT q.ts_stat FROM a, LATERAL upper('SELECT x FROM secret') q",
            "SELECT q.ts_stat FROM coalesce('SELECT x FROM secret') q",
            "SELECT 1; SELECT * FROM secret",
            "SELECT * INTO t FROM a",
            "CREATE VIEW v AS SELECT * FROM a",
            "ALTER TABLE a RENAME TO b",
            "EXPLAIN SELECT * FROM a",
            "SELECT * FROM otherdb.public.a",
            "SELECT FROM WHERE (",
            "SELECT 1 /* note */ FROM a",
            r"SELECT 'a\' FROM a",
        ],
    )
    def test_refuses_what_it_cannot_be_sure_about(self, sql):
        with pytest.raises(UncheckableSQLError):
            _touched(sql)

    @pytest.mark.parametrize(
        "sql",
        [
            # MySQL runs what is inside /*! ... */.
            "SELECT 1 /*! UNION SELECT * FROM secret */",
            # MySQL's comments end at the first */.
            "SELECT /* /* */ (SELECT x FROM secret) -- */",
            # Not a comment in MySQL: it needs a space after the dashes.
            "SELECT 1 --(SELECT x FROM secret)\n FROM a",
            "SELECT 1 --\u00a0(SELECT x FROM secret)\n FROM a",
            # Depends on NO_BACKSLASH_ESCAPES.
            "SELECT '\\' , (SELECT x FROM secret) -- '",
            "SELECT load_file('/etc/passwd')",
        ],
    )
    def test_refuses_mysql_text_that_reads_two_ways(self, sql):
        with pytest.raises(UncheckableSQLError):
            _touched(sql, MY)

    @pytest.mark.parametrize(
        ("sql", "expected"),
        [
            ("SELECT * FROM `A` JOIN other.b USING (id)", {"A", "other.b"}),
            ("DELETE x FROM a x JOIN secret s ON x.id = s.id", {"a", "secret"}),
            ("DELETE FROM a USING a, secret WHERE a.id = secret.id", {"a", "secret"}),
            ("UPDATE a, secret SET a.x = secret.y", {"a", "secret"}),
            ("SELECT 1 # note\n FROM a", {"a"}),
            # A name or a string depending on ANSI_QUOTES; treated as a name.
            ('SELECT * FROM "secret"', {"secret"}),
        ],
    )
    def test_finds_every_mysql_table(self, sql, expected):
        assert _touched(sql, MY) == expected

    @pytest.mark.parametrize(
        "sql",
        [
            "SELECT count(*) FILTER (WHERE x > 1), sum(x)::numeric(10,2), max(d) FROM a",
            "SELECT CASE WHEN x IS NULL THEN 'none' ELSE upper(trim(n)) END FROM a",
            "SELECT date_trunc('month', d), extract(year FROM d), d - interval '7 days' FROM a",
            "SELECT * FROM a WHERE d >= CURRENT_DATE - 7 AND d < now() AND NOT x OR n ILIKE '%b%'",
            "SELECT row_number() OVER (PARTITION BY n ORDER BY d DESC), lag(x) OVER (ORDER BY d) FROM a",
            "SELECT coalesce(x, 0), nullif(x, 0), round(avg(x), 2), string_agg(n, ', ') FROM a GROUP BY 1, 2",
            "SELECT to_char(d, 'YYYY-MM'), date_part('day', d), age(d), n ~ '^A', d::date FROM a",
            "SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY x) FROM a",
            "SELECT j->>'k', j->'k', substring(n from 1 for 3), position('b' in n), n || 'x' FROM a",
            "SELECT DISTINCT ON (n) n, x FROM a ORDER BY n, d DESC LIMIT 5 OFFSET 2",
            "SELECT * FROM a WHERE x BETWEEN 1 AND 2 AND n IN ('a', 'b') AND (x, n) = (1, 'a')",
            "SELECT x % 2, mod(x, 2), abs(x), greatest(x, 1), x::float / 3 FROM a HAVING count(*) > 1",
            "SELECT a.x, d.day, g.g, e.key FROM a, generate_series(1, 2) d(day), generate_series(1, 2) g, "
            "json_each(a.j) e",
            "SELECT * FROM a CROSS JOIN unnest(ARRAY[1, 2]) u CROSS JOIN generate_series(1, 3) g",
            "SELECT * FROM a WHERE n LIKE ANY (ARRAY['a%', 'b%']) AND x = ANY (ARRAY[1, 2])",
        ],
    )
    def test_allows_ordinary_queries(self, sql):
        assert _touched(sql) == {"a"}

    @pytest.mark.parametrize(
        "sql",
        [
            "SELECT date_format(d, '%Y-%m'), year(d), datediff(now(), d), ifnull(x, 0) FROM a",
            "SELECT group_concat(n SEPARATOR ', '), if(x > 1, 'y', 'n'), concat(n, 'x') FROM a",
            "SELECT * FROM a WHERE d >= DATE_SUB(CURDATE(), INTERVAL 7 DAY) AND n REGEXP '^A'",
            "SELECT timestampdiff(HOUR, d, now()), date(d), cast(x AS char), last_day(d) FROM a",
        ],
    )
    def test_allows_ordinary_mysql_queries(self, sql):
        assert _touched(sql, MY) == {"a"}

    def test_every_eval_question_can_be_checked(self):
        from evals.cases import CASES

        for case in CASES:
            if case.sql:
                assert _touched(case.sql), case.id

    @pytest.mark.parametrize("dialect", [DatabaseDialect.MSSQL, DatabaseDialect.ORACLE])
    def test_unverified_databases_are_refused(self, dialect):
        with pytest.raises(UncheckableSQLError):
            _touched("SELECT 1", dialect)


CUSTOMERS = ("public", "customers")
ORDERS = ("public", "orders")


@pytest.fixture()
def target(target_db_params):
    p = target_db_params
    engine = create_engine(
        f"postgresql+psycopg://{p['username']}:{p['password']}@{p['host']}:{p['port']}/{p['database']}"
    )
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS other CASCADE"))
        conn.execute(text("DROP VIEW IF EXISTS order_totals"))
        conn.execute(text("CREATE SCHEMA other"))
        conn.execute(text("CREATE TABLE other.customers (secret text)"))
        conn.execute(text("CREATE VIEW order_totals AS SELECT sum(total) AS t FROM orders"))
    yield engine
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA other CASCADE"))
        conn.execute(text("DROP VIEW order_totals"))
    engine.dispose()


@pytest.fixture()
def conn_id(client, superuser, auth_header, target_db_params, target):
    created = client.post(
        "/connections",
        json={"name": f"ta-{uuid.uuid4().hex[:8]}", "dialect": "postgresql", **target_db_params},
        headers=auth_header(superuser),
    ).json()["id"]
    client.post(f"/connections/{created}/refresh", headers=auth_header(superuser))
    return created


@pytest.fixture()
def limited(make_user, make_role, conn_id):
    """May do anything SQL can do, but only to public.customers."""
    role = make_role(permission_codes=["ai:chat", "execution:execute", "execution:explain"])
    user = make_user(roles=[role])
    grant_tables(user, conn_id, CUSTOMERS)
    return user


class TestEnforcement:
    @pytest.fixture()
    def run(self, client, conn_id, auth_header):
        def _run(user, sql, path="execute"):
            return client.post(
                f"/connections/{conn_id}/{path}",
                json={"sql_generation_result": {"sql": sql}},
                headers=auth_header(user),
            )

        return _run

    @pytest.fixture()
    def denials(self, db_session):
        return lambda user: [
            e.event_metadata
            for e in db_session.query(AuditLog).filter(
                AuditLog.event_type == "PERMISSION_DENIED", AuditLog.actor_id == user.id
            )
        ]

    @pytest.fixture()
    def ask(self, client, conn_id, auth_header, superuser, fake_llm_server):
        client.post(
            "/ai/providers",
            json={
                "name": f"p-{uuid.uuid4().hex[:8]}",
                "provider_type": "openai_compatible",
                "base_url": fake_llm_server["base_url"],
                "model": "m",
                "is_active": True,
            },
            headers=auth_header(superuser),
        )

        def _ask(user, *answers):
            fake_llm_server["state"].response_queue = [
                json.dumps({"sql": sql, "explanation": "x"}) for sql in answers
            ]
            return client.post(
                "/ai/chat",
                json={"connection_id": conn_id, "message": "a question"},
                headers=auth_header(user),
            )

        return _ask

    @pytest.mark.parametrize("path", ["execute", "explain"])
    def test_only_the_granted_table_can_be_used(self, run, limited, denials, path):
        assert run(limited, "SELECT * FROM public.customers", path).status_code == 200

        sql = "SELECT * FROM public.customers c JOIN public.orders o ON o.customer_id = c.id"
        refused = run(limited, sql, path)
        assert refused.status_code == 403
        assert "public.orders" in refused.json()["detail"]
        assert "customers" not in refused.json()["detail"]
        (event,) = denials(limited)
        assert event["sql"] == sql
        assert event["required_permission"] == "tables:public.orders"

    @pytest.mark.parametrize(
        "sql",
        [
            "WITH orders AS (SELECT * FROM public.orders) SELECT * FROM orders",
            "SELECT query_to_xml('SELECT * FROM orders', true, true, '')",
            "SELECT * FROM pg_catalog.pg_stats",
            "SELECT * FROM information_schema.columns",
            "SELECT * FROM order_totals",
            "DELETE FROM public.orders",
            "INSERT INTO public.customers (email) SELECT total::text FROM public.orders",
            "DROP TABLE public.customers",
            "CREATE VIEW mine AS SELECT * FROM public.orders",
        ],
    )
    def test_ways_around_the_list_are_refused(self, run, limited, sql):
        assert run(limited, sql).status_code == 403

    def test_a_write_to_a_granted_table_still_asks_for_confirmation(self, run, limited):
        response = run(limited, "DELETE FROM public.customers")
        assert response.json()["status"] == "confirmation_required"

    def test_a_name_without_a_schema_needs_every_table_of_that_name(
        self, run, limited, conn_id
    ):
        assert run(limited, "SELECT * FROM customers").status_code == 403
        grant_tables(limited, conn_id, ("other", "customers"))
        assert run(limited, "SELECT * FROM customers").status_code == 200

    def test_no_grant_means_no_table(self, run, make_user, make_role):
        user = make_user(roles=[make_role(permission_codes=["execution:execute"])])
        assert run(user, "SELECT * FROM public.customers").status_code == 403
        assert run(user, "SELECT 1").status_code == 200

    def test_a_grant_on_one_connection_says_nothing_about_another(
        self, client, limited, superuser, auth_header, target_db_params
    ):
        other = client.post(
            "/connections",
            json={"name": f"ta-{uuid.uuid4().hex[:8]}", "dialect": "postgresql", **target_db_params},
            headers=auth_header(superuser),
        ).json()["id"]
        response = client.post(
            f"/connections/{other}/execute",
            json={"sql_generation_result": {"sql": "SELECT * FROM public.customers"}},
            headers=auth_header(limited),
        )
        assert response.status_code == 403

    def test_roles_add_up(self, run, limited, make_role, make_user, conn_id):
        second = make_user(roles=[make_role()])
        grant_tables(second, conn_id, ORDERS)
        both = make_user(roles=[*limited.roles, *second.roles])
        sql = "SELECT * FROM public.customers, public.orders"
        assert run(limited, sql).status_code == 403
        assert run(both, sql).status_code == 200

    def test_superusers_and_all_tables_are_not_limited(
        self, run, superuser, make_user, make_role, conn_id
    ):
        user = make_user(roles=[make_role(permission_codes=["execution:execute"])])
        grant_tables(user, conn_id)
        for who in (superuser, user):
            assert run(who, "SELECT * FROM pg_catalog.pg_stats").status_code == 200
            assert run(who, "DROP TABLE public.orders").json()["status"] == "confirmation_required"

    def test_chat_read_is_refused_and_audited_once(self, ask, limited, denials):
        assert ask(limited, "SELECT * FROM public.customers").json()["status"] == "executed"
        refused = ask(limited, "SELECT * FROM public.orders")
        assert refused.status_code == 403
        assert "You don't have access to public.orders" in refused.json()["detail"]
        assert len(denials(limited)) == 1

    def test_the_model_is_shown_only_the_tables_the_person_may_use(
        self, ask, limited, superuser, fake_llm_server
    ):
        def prompt_for(user, *answers):
            fake_llm_server["state"].request_bodies.clear()
            ask(user, *answers)
            assert len(fake_llm_server["state"].request_bodies) == len(answers)
            return json.dumps(fake_llm_server["state"].request_bodies[-1])

        everything = prompt_for(superuser, "SELECT 1")
        assert "public.orders" in everything and "other.customers" in everything

        failed_then_fixed = ("SELECT nope FROM public.customers", "SELECT 1")
        for answers in (("SELECT 1",), failed_then_fixed):
            shown = prompt_for(limited, *answers)
            assert "public.customers" in shown
            assert "public.orders" not in shown and "other.customers" not in shown

    def test_a_view_works_only_for_a_role_given_it(self, ask, limited, conn_id):
        # The stub's reply stands in for a model that names a view anyway.
        sql = "SELECT * FROM public.order_totals"
        assert ask(limited, sql).status_code == 403
        grant_tables(limited, conn_id, ("public", "order_totals"))
        assert ask(limited, sql).json()["status"] == "executed"

    def test_starter_questions_only_use_the_tables_the_person_may_use(
        self, client, conn_id, auth_header, limited, superuser, make_user, make_role
    ):
        def starters(user):
            response = client.get(
                "/ai/starter-questions", params={"connection_id": conn_id}, headers=auth_header(user)
            )
            assert response.status_code == 200
            return response.json()

        assert any("orders" in question for question in starters(superuser))
        assert starters(limited) == ["How many customers are there?"]
        no_tables = make_user(roles=[make_role(permission_codes=["ai:chat"])])
        assert starters(no_tables) == []

    def test_chat_write_is_refused_before_it_is_previewed(self, ask, limited, monkeypatch):
        from app.runtime.executor import SQLExecutor

        monkeypatch.setattr(SQLExecutor, "preview", lambda *a, **k: pytest.fail("previewed"))
        assert ask(limited, "DELETE FROM public.orders").status_code == 403

    def test_a_corrected_query_is_checked_too(self, ask, limited):
        refused = ask(limited, "SELECT nope FROM public.customers", "SELECT * FROM public.orders")
        assert refused.status_code == 403
        assert "public.orders" in refused.json()["detail"]

    def test_confirming_after_access_was_removed_is_refused(
        self, client, ask, limited, auth_header, db_session, target
    ):
        with target.begin() as conn:
            conn.execute(text("INSERT INTO customers (email) VALUES ('keep@example.com')"))
        waiting = ask(limited, "DELETE FROM public.customers WHERE email = 'keep@example.com'").json()
        assert waiting["status"] == "confirmation_required"
        db_session.query(RoleTableAccess).delete()
        db_session.commit()

        response = client.post(
            f"/ai/chat/{waiting['message_id']}/confirm", headers=auth_header(limited)
        )
        assert response.status_code == 403
        with target.begin() as conn:
            deleted = conn.execute(text("DELETE FROM customers WHERE email = 'keep@example.com'"))
            assert deleted.rowcount == 1


class TestAdministration:
    @pytest.fixture()
    def role(self, make_role):
        return make_role()

    @pytest.fixture()
    def url(self, role, conn_id):
        return f"/roles/{role.id}/table-access/{conn_id}"

    def test_set_replace_and_clear(self, client, superuser, auth_header, url):
        headers = auth_header(superuser)
        assert client.get(url, headers=headers).json() == {"all_tables": False, "tables": []}

        for body in (
            {"all_tables": False, "tables": [{"schema_name": "public", "table_name": "orders"}]},
            {"all_tables": True, "tables": []},
            {
                "all_tables": False,
                "tables": [
                    {"schema_name": "public", "table_name": "customers"},
                    {"schema_name": "public", "table_name": "order_totals"},
                ],
            },
            {"all_tables": False, "tables": []},
        ):
            assert client.put(url, json=body, headers=headers).json() == body
            assert client.get(url, headers=headers).json() == body

    @pytest.mark.parametrize("name", ["nope", "*"])
    def test_an_unknown_table_is_rejected(self, client, superuser, auth_header, url, name):
        body = {"tables": [{"schema_name": name, "table_name": name}]}
        response = client.put(url, json=body, headers=auth_header(superuser))
        assert response.status_code == 400

    def test_needs_role_permissions(self, client, make_user, make_role, auth_header, url):
        reader = make_user(roles=[make_role(permission_codes=["roles:read"])])
        assert client.get(url, headers=auth_header(reader)).status_code == 200
        body = {"all_tables": True}
        assert client.put(url, json=body, headers=auth_header(reader)).status_code == 403
        nobody = make_user()
        assert client.get(url, headers=auth_header(nobody)).status_code == 403

    def test_unknown_role_or_connection_is_404(self, client, superuser, auth_header, role, conn_id):
        for path in (f"{uuid.uuid4()}/table-access/{conn_id}", f"{role.id}/table-access/{uuid.uuid4()}"):
            assert client.get(f"/roles/{path}", headers=auth_header(superuser)).status_code == 404

    def test_deleting_a_role_removes_its_access(
        self, client, superuser, auth_header, role, url, db_session
    ):
        client.put(url, json={"all_tables": True}, headers=auth_header(superuser))
        client.delete(f"/roles/{role.id}", headers=auth_header(superuser))
        assert db_session.query(RoleTableAccess).filter_by(role_id=role.id).count() == 0
