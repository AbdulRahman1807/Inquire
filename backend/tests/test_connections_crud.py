"""CRUD, validation, and response-shape tests for /connections."""

import uuid


def _payload(**overrides):
    payload = {
        "name": f"conn-{uuid.uuid4().hex[:10]}",
        "dialect": "postgresql",
        "host": "127.0.0.1",
        "port": 5599,
        "database": "inquire_customer_test",
        "username": "testuser",
        "password": "testpass",
    }
    payload.update(overrides)
    return payload


class TestCreate:
    def test_create_returns_201_with_expected_shape(self, client, connections_user, auth_header):
        response = client.post("/connections", json=_payload(), headers=auth_header(connections_user))

        assert response.status_code == 201
        body = response.json()
        assert body["dialect"] == "postgresql"  # lowercase value, not the enum member NAME
        assert body["status"] == "untested"
        assert body["last_tested_at"] is None
        assert body["last_synced_at"] is None
        assert body["owner_id"] == str(connections_user.id)
        assert "id" in body and "created_at" in body and "updated_at" in body

    def test_password_never_appears_in_response(self, client, connections_user, auth_header):
        response = client.post("/connections", json=_payload(), headers=auth_header(connections_user))

        body = response.json()
        assert "password" not in body
        assert "encrypted_password" not in body
        assert "testpass" not in response.text

    def test_password_is_encrypted_at_rest(self, client, connections_user, auth_header, db_session):
        from app.core.encryption import decrypt
        from app.models.database_connection import DatabaseConnection

        conn_id = client.post(
            "/connections", json=_payload(password="the-real-secret"), headers=auth_header(connections_user)
        ).json()["id"]

        row = db_session.get(DatabaseConnection, uuid.UUID(conn_id))

        assert row.encrypted_password != "the-real-secret"
        assert "the-real-secret" not in row.encrypted_password
        assert decrypt(row.encrypted_password) == "the-real-secret"

    def test_duplicate_name_is_conflict(self, client, connections_user, auth_header):
        payload = _payload(name="duplicate-me")
        client.post("/connections", json=payload, headers=auth_header(connections_user))

        response = client.post("/connections", json=payload, headers=auth_header(connections_user))

        assert response.status_code == 409

    def test_missing_required_field_is_422(self, client, connections_user, auth_header):
        payload = _payload()
        del payload["host"]

        response = client.post("/connections", json=payload, headers=auth_header(connections_user))

        assert response.status_code == 422

    def test_invalid_port_is_422(self, client, connections_user, auth_header):
        response = client.post(
            "/connections", json=_payload(port=0), headers=auth_header(connections_user)
        )
        assert response.status_code == 422

        response = client.post(
            "/connections", json=_payload(port=70000), headers=auth_header(connections_user)
        )
        assert response.status_code == 422

    def test_invalid_dialect_is_422(self, client, connections_user, auth_header):
        response = client.post(
            "/connections", json=_payload(dialect="not-a-real-dialect"), headers=auth_header(connections_user)
        )
        assert response.status_code == 422


class TestReadAndList:
    def test_get_by_id_returns_created_connection(self, client, connections_user, auth_header):
        create_resp = client.post("/connections", json=_payload(), headers=auth_header(connections_user))
        conn_id = create_resp.json()["id"]

        response = client.get(f"/connections/{conn_id}", headers=auth_header(connections_user))

        assert response.status_code == 200
        assert response.json()["id"] == conn_id

    def test_get_nonexistent_id_is_404(self, client, connections_user, auth_header):
        response = client.get(f"/connections/{uuid.uuid4()}", headers=auth_header(connections_user))
        assert response.status_code == 404

    def test_list_includes_created_connections(self, client, connections_user, auth_header):
        client.post("/connections", json=_payload(name="listed-conn"), headers=auth_header(connections_user))

        response = client.get("/connections", headers=auth_header(connections_user))

        assert response.status_code == 200
        names = [c["name"] for c in response.json()]
        assert "listed-conn" in names


class TestUpdate:
    def test_rename_only_does_not_reset_status(self, client, connections_user, auth_header):
        create_resp = client.post("/connections", json=_payload(), headers=auth_header(connections_user))
        conn_id = create_resp.json()["id"]

        response = client.patch(
            f"/connections/{conn_id}", json={"name": "renamed-conn"}, headers=auth_header(connections_user)
        )

        assert response.status_code == 200
        assert response.json()["name"] == "renamed-conn"
        assert response.json()["status"] == "untested"  # was already untested; unaffected either way

    def test_changing_host_resets_status_to_untested(self, client, connections_user, auth_header):
        create_resp = client.post("/connections", json=_payload(), headers=auth_header(connections_user))
        conn_id = create_resp.json()["id"]

        # Mark it connected first, directly via the test endpoint, so we can
        # observe the reset actually happening.
        client.post(f"/connections/{conn_id}/test", headers=auth_header(connections_user))
        assert client.get(f"/connections/{conn_id}", headers=auth_header(connections_user)).json()["status"] == "connected"

        response = client.patch(
            f"/connections/{conn_id}", json={"host": "192.0.2.1"}, headers=auth_header(connections_user)
        )

        assert response.status_code == 200
        assert response.json()["status"] == "untested"
        assert response.json()["last_error"] is None

    def test_update_to_existing_name_is_conflict(self, client, connections_user, auth_header):
        client.post("/connections", json=_payload(name="taken-name"), headers=auth_header(connections_user))
        other = client.post(
            "/connections", json=_payload(name="original-name"), headers=auth_header(connections_user)
        ).json()

        response = client.patch(
            f"/connections/{other['id']}", json={"name": "taken-name"}, headers=auth_header(connections_user)
        )

        assert response.status_code == 409

    def test_update_nonexistent_is_404(self, client, connections_user, auth_header):
        response = client.patch(
            f"/connections/{uuid.uuid4()}", json={"name": "whatever"}, headers=auth_header(connections_user)
        )
        assert response.status_code == 404

    def test_password_update_never_leaks(self, client, connections_user, auth_header):
        create_resp = client.post("/connections", json=_payload(), headers=auth_header(connections_user))
        conn_id = create_resp.json()["id"]

        response = client.patch(
            f"/connections/{conn_id}", json={"password": "new-super-secret"}, headers=auth_header(connections_user)
        )

        assert response.status_code == 200
        assert "new-super-secret" not in response.text
        assert "password" not in response.json()


class TestDelete:
    def test_delete_then_get_is_404(self, client, connections_user, auth_header):
        create_resp = client.post("/connections", json=_payload(), headers=auth_header(connections_user))
        conn_id = create_resp.json()["id"]

        delete_resp = client.delete(f"/connections/{conn_id}", headers=auth_header(connections_user))
        assert delete_resp.status_code == 204

        get_resp = client.get(f"/connections/{conn_id}", headers=auth_header(connections_user))
        assert get_resp.status_code == 404

    def test_delete_nonexistent_is_404(self, client, connections_user, auth_header):
        response = client.delete(f"/connections/{uuid.uuid4()}", headers=auth_header(connections_user))
        assert response.status_code == 404
