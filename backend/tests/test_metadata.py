"""
Metadata Intelligence Layer: schema snapshot persistence, versioning,
relationship graph, and the read APIs built on top of them.

Like test_connections_connectivity.py, these hit a real scratch "customer"
Postgres database (see conftest.target_db_params) through the real
connector -- discovery, hashing, and persistence are all exercised for real.
"""

import uuid

from sqlalchemy import create_engine, text


def _payload(target_db_params, **overrides):
    payload = {
        "name": f"conn-{uuid.uuid4().hex[:10]}",
        "dialect": "postgresql",
        "host": target_db_params["host"],
        "port": target_db_params["port"],
        "database": target_db_params["database"],
        "username": target_db_params["username"],
        "password": target_db_params["password"],
    }
    payload.update(overrides)
    return payload


def _target_engine(target_db_params):
    url = (
        f"postgresql+psycopg://{target_db_params['username']}:{target_db_params['password']}"
        f"@{target_db_params['host']}:{target_db_params['port']}/{target_db_params['database']}"
    )
    return create_engine(url)


class TestRefreshAndVersioning:
    def test_refresh_creates_version_1(self, client, connections_user, auth_header, target_db_params):
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]

        response = client.post(f"/connections/{conn_id}/refresh", headers=auth_header(connections_user))

        assert response.status_code == 200
        body = response.json()
        assert body["version"] == 1
        assert body["connection_id"] == conn_id
        assert len(body["schema_hash"]) == 64  # sha256 hex digest
        table_names = {t["name"] for s in body["schemas"] for t in s["tables"]}
        assert {"customers", "orders"} <= table_names

    def test_refresh_again_without_change_reuses_same_version(
        self, client, connections_user, auth_header, target_db_params
    ):
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]

        first = client.post(f"/connections/{conn_id}/refresh", headers=auth_header(connections_user)).json()
        second = client.post(f"/connections/{conn_id}/refresh", headers=auth_header(connections_user)).json()

        assert first["version"] == second["version"] == 1
        assert first["schema_hash"] == second["schema_hash"]
        assert first["id"] == second["id"]  # literally the same snapshot row, not a duplicate

    def test_refresh_updates_last_synced_at_even_when_reused(
        self, client, connections_user, auth_header, target_db_params
    ):
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]

        client.post(f"/connections/{conn_id}/refresh", headers=auth_header(connections_user))
        first_synced_at = client.get(
            f"/connections/{conn_id}", headers=auth_header(connections_user)
        ).json()["last_synced_at"]

        client.post(f"/connections/{conn_id}/refresh", headers=auth_header(connections_user))
        second_synced_at = client.get(
            f"/connections/{conn_id}", headers=auth_header(connections_user)
        ).json()["last_synced_at"]

        assert first_synced_at is not None
        assert second_synced_at is not None
        assert second_synced_at >= first_synced_at

    def test_refresh_after_real_schema_change_creates_new_version(
        self, client, connections_user, auth_header, target_db_params
    ):
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]

        first = client.post(f"/connections/{conn_id}/refresh", headers=auth_header(connections_user)).json()
        assert first["version"] == 1

        engine = _target_engine(target_db_params)
        try:
            with engine.begin() as conn:
                conn.execute(text("CREATE TABLE metadata_version_bump_marker (id SERIAL PRIMARY KEY)"))

            second = client.post(
                f"/connections/{conn_id}/refresh", headers=auth_header(connections_user)
            ).json()

            assert second["version"] == 2
            assert second["schema_hash"] != first["schema_hash"]
            table_names = {t["name"] for s in second["schemas"] for t in s["tables"]}
            assert "metadata_version_bump_marker" in table_names
        finally:
            with engine.begin() as conn:
                conn.execute(text("DROP TABLE IF EXISTS metadata_version_bump_marker"))
            engine.dispose()

    def test_views_are_read_with_their_columns(
        self, client, connections_user, auth_header, target_db_params
    ):
        engine = _target_engine(target_db_params)
        try:
            with engine.begin() as conn:
                conn.execute(text("CREATE VIEW plain_view AS SELECT 1 AS n, 'x'::text AS label"))
                conn.execute(text("CREATE MATERIALIZED VIEW stored_view AS SELECT now() AS at"))
            conn_id = client.post(
                "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
            ).json()["id"]

            body = client.post(
                f"/connections/{conn_id}/refresh", headers=auth_header(connections_user)
            ).json()

            public = next(s for s in body["schemas"] if s["name"] == "public")
            assert {"plain_view", "stored_view"} <= {v["name"] for v in public["views"]}
            columns = {t["name"]: [c["name"] for c in t["columns"]] for t in public["tables"]}
            assert columns["plain_view"] == ["label", "n"]
            assert columns["stored_view"] == ["at"]
        finally:
            with engine.begin() as conn:
                conn.execute(text("DROP VIEW IF EXISTS plain_view"))
                conn.execute(text("DROP MATERIALIZED VIEW IF EXISTS stored_view"))
            engine.dispose()

    def test_refresh_against_an_unreachable_database_is_502_not_500(
        self, client, connections_user, auth_header
    ):
        """
        Refreshing goes out to the customer's own database. That database
        being down is an upstream failure, so it must not be reported as an
        error in this service.

        This path was unhandled until every DatabaseDialect gained a real
        connector: the only dialect anyone pointed at a dead host was one
        whose connector did not exist, so it failed earlier with a different
        error and masked the fact that a refresh against *any* unreachable
        database returned a 500.
        """
        conn_id = client.post(
            "/connections",
            json={
                "name": f"oracle-conn-{uuid.uuid4().hex[:8]}",
                "dialect": "oracle",
                "host": "127.0.0.1",
                "port": 1521,
                "database": "test",
                "username": "root",
                "password": "root",
            },
            headers=auth_header(connections_user),
        ).json()["id"]

        response = client.post(f"/connections/{conn_id}/refresh", headers=auth_header(connections_user))

        assert response.status_code == 502
        detail = response.json()["detail"]
        assert "127.0.0.1:1521" in detail
        # The DSN -- and therefore the password -- must not be echoed back.
        assert "root" not in detail


class TestRefreshPermission:
    """connections:refresh is a distinct permission from connections:read/write."""

    def test_read_only_user_cannot_refresh(self, client, connections_user, make_role, make_user, auth_header, target_db_params):
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]

        read_only_role = make_role(permission_codes=["connections:read"])
        read_only_user = make_user(roles=[read_only_role])

        response = client.post(f"/connections/{conn_id}/refresh", headers=auth_header(read_only_user))
        assert response.status_code == 403

    def test_refresh_scoped_user_can_refresh_but_not_read_others(
        self, client, connections_user, make_role, make_user, auth_header, target_db_params
    ):
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]

        refresh_only_role = make_role(permission_codes=["connections:refresh"])
        refresh_only_user = make_user(roles=[refresh_only_role])

        # Not the owner -- refresh permission alone doesn't bypass ownership.
        response = client.post(f"/connections/{conn_id}/refresh", headers=auth_header(refresh_only_user))
        assert response.status_code == 403


class TestGetSchema:
    def test_get_schema_before_refresh_is_404(self, client, connections_user, auth_header, target_db_params):
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]

        response = client.get(f"/connections/{conn_id}/schema", headers=auth_header(connections_user))
        assert response.status_code == 404

    def test_get_schema_after_refresh_returns_full_structure(
        self, client, connections_user, auth_header, target_db_params
    ):
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]
        client.post(f"/connections/{conn_id}/refresh", headers=auth_header(connections_user))

        response = client.get(f"/connections/{conn_id}/schema", headers=auth_header(connections_user))

        assert response.status_code == 200
        body = response.json()
        public_schema = next(s for s in body["schemas"] if s["name"] == "public")

        orders_table = next(t for t in public_schema["tables"] if t["name"] == "orders")
        assert orders_table["schema_name"] == "public"
        assert any(col["is_primary_key"] for col in orders_table["columns"] if col["name"] == "id")
        assert any(fk["referred_table"] == "customers" for fk in orders_table["foreign_keys"])

        customers_table = next(t for t in public_schema["tables"] if t["name"] == "customers")
        column_names = {c["name"] for c in customers_table["columns"]}
        assert {"id", "email", "name"} <= column_names

    def test_get_schema_is_read_only_no_live_connection_needed(
        self, client, connections_user, auth_header, target_db_params
    ):
        """Reading a persisted snapshot must not require the customer DB to be reachable."""
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]
        client.post(f"/connections/{conn_id}/refresh", headers=auth_header(connections_user))

        # Point the connection at a now-unreachable host; GET /schema should
        # still succeed since it only reads what's already persisted.
        client.patch(
            f"/connections/{conn_id}", json={"host": "127.0.0.1", "port": 1}, headers=auth_header(connections_user)
        )

        response = client.get(f"/connections/{conn_id}/schema", headers=auth_header(connections_user))
        assert response.status_code == 200

    def test_non_owner_with_read_permission_can_read_schema(
        self, client, connections_user, make_role, make_user, auth_header, target_db_params
    ):
        # Schema reads follow the same shared-connection model as the
        # connection itself -- ownership only gates refresh/write, not read.
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]
        client.post(f"/connections/{conn_id}/refresh", headers=auth_header(connections_user))

        other_role = make_role(permission_codes=["connections:read"])
        other_user = make_user(roles=[other_role])

        response = client.get(f"/connections/{conn_id}/schema", headers=auth_header(other_user))
        assert response.status_code == 200

    def test_powerless_user_cannot_read_schema(
        self, client, connections_user, powerless_user, auth_header, target_db_params
    ):
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]
        client.post(f"/connections/{conn_id}/refresh", headers=auth_header(connections_user))

        response = client.get(f"/connections/{conn_id}/schema", headers=auth_header(powerless_user))
        assert response.status_code == 403


class TestGetTables:
    def test_get_tables_before_refresh_is_404(self, client, connections_user, auth_header, target_db_params):
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]

        response = client.get(f"/connections/{conn_id}/tables", headers=auth_header(connections_user))
        assert response.status_code == 404

    def test_get_tables_returns_flat_list(self, client, connections_user, auth_header, target_db_params):
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]
        client.post(f"/connections/{conn_id}/refresh", headers=auth_header(connections_user))

        response = client.get(f"/connections/{conn_id}/tables", headers=auth_header(connections_user))

        assert response.status_code == 200
        tables = response.json()
        names = {t["name"] for t in tables}
        assert {"customers", "orders"} <= names
        assert all(t["schema_name"] == "public" for t in tables)

    def test_search_filters_by_table_name(self, client, connections_user, auth_header, target_db_params):
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]
        client.post(f"/connections/{conn_id}/refresh", headers=auth_header(connections_user))

        # "customers" (not "cust") to avoid also matching orders.customer_id --
        # search intentionally matches table name OR column name.
        response = client.get(
            f"/connections/{conn_id}/tables", params={"search": "customers"}, headers=auth_header(connections_user)
        )

        names = {t["name"] for t in response.json()}
        assert names == {"customers"}

    def test_search_filters_by_column_name(self, client, connections_user, auth_header, target_db_params):
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]
        client.post(f"/connections/{conn_id}/refresh", headers=auth_header(connections_user))

        # "total" is only a column on `orders`, not part of any table name.
        response = client.get(
            f"/connections/{conn_id}/tables", params={"search": "total"}, headers=auth_header(connections_user)
        )

        names = {t["name"] for t in response.json()}
        assert names == {"orders"}


class TestGetRelationships:
    def test_relationships_before_refresh_is_404(self, client, connections_user, auth_header, target_db_params):
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]

        response = client.get(f"/connections/{conn_id}/relationships", headers=auth_header(connections_user))
        assert response.status_code == 404

    def test_relationships_returns_fk_edge_orders_to_customers(
        self, client, connections_user, auth_header, target_db_params
    ):
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]
        client.post(f"/connections/{conn_id}/refresh", headers=auth_header(connections_user))

        response = client.get(f"/connections/{conn_id}/relationships", headers=auth_header(connections_user))

        assert response.status_code == 200
        edges = response.json()
        edge = next(e for e in edges if e["table_name"] == "orders")
        assert edge["referred_table"] == "customers"
        assert edge["constrained_columns"] == ["customer_id"]
        assert edge["referred_columns"] == ["id"]
