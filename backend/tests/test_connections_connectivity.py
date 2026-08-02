"""
Connection testing, graceful failure handling, and schema discovery.

These exercise the real connector against a real scratch "customer" Postgres
database (see conftest.target_db_params) -- not mocks -- since the whole
point of this vertical is that dialect/version detection and Inspector-based
discovery actually work against SQLAlchemy's real dialect system.
"""

import uuid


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


class TestConnectionTesting:
    def test_successful_test_returns_dialect_version_latency(
        self, client, connections_user, auth_header, target_db_params
    ):
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]

        response = client.post(f"/connections/{conn_id}/test", headers=auth_header(connections_user))

        assert response.status_code == 200
        body = response.json()
        assert body["success"] is True
        assert body["dialect"] == "postgresql"
        assert body["driver"] == "psycopg"
        assert body["server_version"] is not None
        assert isinstance(body["latency_ms"], float)

    def test_successful_test_persists_connected_status(
        self, client, connections_user, auth_header, target_db_params
    ):
        conn_id = client.post(
            "/connections", json=_payload(target_db_params), headers=auth_header(connections_user)
        ).json()["id"]

        client.post(f"/connections/{conn_id}/test", headers=auth_header(connections_user))

        conn = client.get(f"/connections/{conn_id}", headers=auth_header(connections_user)).json()
        assert conn["status"] == "connected"
        assert conn["last_tested_at"] is not None
        assert conn["last_error"] is None

    def test_wrong_password_fails_gracefully_not_500(
        self, client, connections_user, auth_header, target_db_params
    ):
        conn_id = client.post(
            "/connections",
            json=_payload(target_db_params, password="definitely-the-wrong-password"),
            headers=auth_header(connections_user),
        ).json()["id"]

        response = client.post(f"/connections/{conn_id}/test", headers=auth_header(connections_user))

        assert response.status_code == 200  # a failed *connection* is not a failed *request*
        body = response.json()
        assert body["success"] is False
        assert body["message"]

    def test_wrong_password_persists_failed_status_with_error(
        self, client, connections_user, auth_header, target_db_params
    ):
        conn_id = client.post(
            "/connections",
            json=_payload(target_db_params, password="definitely-the-wrong-password"),
            headers=auth_header(connections_user),
        ).json()["id"]

        client.post(f"/connections/{conn_id}/test", headers=auth_header(connections_user))

        conn = client.get(f"/connections/{conn_id}", headers=auth_header(connections_user)).json()
        assert conn["status"] == "failed"
        assert conn["last_error"]

    def test_unreachable_host_fails_gracefully_not_500(
        self, client, connections_user, auth_header, target_db_params
    ):
        conn_id = client.post(
            "/connections",
            json=_payload(target_db_params, host="127.0.0.1", port=1),  # nothing listens on port 1
            headers=auth_header(connections_user),
        ).json()["id"]

        response = client.post(f"/connections/{conn_id}/test", headers=auth_header(connections_user))

        assert response.status_code == 200
        assert response.json()["success"] is False

    def test_nonexistent_database_fails_gracefully_not_500(
        self, client, connections_user, auth_header, target_db_params
    ):
        conn_id = client.post(
            "/connections",
            json=_payload(target_db_params, database="this_database_does_not_exist"),
            headers=auth_header(connections_user),
        ).json()["id"]

        response = client.post(f"/connections/{conn_id}/test", headers=auth_header(connections_user))

        assert response.status_code == 200
        assert response.json()["success"] is False

    def test_an_unsupported_database_is_rejected_at_creation(
        self, client, connections_user, auth_header
    ):
        """
        Every DatabaseDialect value now has a connector and an execution
        dialect behind it (asserted in test_dialects.py), so there is no
        longer a storable-but-unsupported database to reach. The refusal
        moved earlier instead: an unrecognised name never becomes a stored
        connection at all.

        That is the intended shape. A connection that succeeds reads as one
        this system stands behind, so the place to say no is before it
        exists -- not at the moment someone tries to run a query against it.
        """
        response = client.post(
            "/connections",
            json={
                "name": f"duckdb-conn-{uuid.uuid4().hex[:8]}",
                "dialect": "duckdb",
                "host": "127.0.0.1",
                "port": 1234,
                "database": "test",
                "username": "root",
                "password": "root",
            },
            headers=auth_header(connections_user),
        )

        assert response.status_code == 422

    def test_a_supported_database_that_is_unreachable_reports_cleanly(
        self, client, connections_user, auth_header
    ):
        """
        Oracle is supported but almost certainly not running on this
        machine. An unreachable server is a reported failure, not an error:
        200 with success=false, the same as any other connection that could
        not be established. A 500 here would say the fault was ours.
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

        response = client.post(f"/connections/{conn_id}/test", headers=auth_header(connections_user))

        assert response.status_code == 200
        assert response.json()["success"] is False


# Schema discovery is no longer a live, unpersisted endpoint -- see
# test_metadata.py for the refresh/persist/read/tables/relationships suite.
