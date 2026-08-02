"""
RBAC permission checks and per-row ownership checks for /connections.

These are two independent axes (see DatabaseConnectionService docstring):
RBAC permissions gate whether a user can use the endpoints at all; ownership
additionally restricts *which* connections a non-superuser may touch.
"""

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


class TestPermissionGate:
    """A user with zero permissions is blocked at every endpoint, regardless of ownership."""

    def test_powerless_user_cannot_create(self, client, powerless_user, auth_header):
        response = client.post("/connections", json=_payload(), headers=auth_header(powerless_user))
        assert response.status_code == 403

    def test_powerless_user_cannot_list(self, client, powerless_user, auth_header):
        response = client.get("/connections", headers=auth_header(powerless_user))
        assert response.status_code == 403

    def test_powerless_user_cannot_get(self, client, connections_user, powerless_user, auth_header):
        conn_id = client.post(
            "/connections", json=_payload(), headers=auth_header(connections_user)
        ).json()["id"]

        response = client.get(f"/connections/{conn_id}", headers=auth_header(powerless_user))
        assert response.status_code == 403

    def test_powerless_user_cannot_update(self, client, connections_user, powerless_user, auth_header):
        conn_id = client.post(
            "/connections", json=_payload(), headers=auth_header(connections_user)
        ).json()["id"]

        response = client.patch(
            f"/connections/{conn_id}", json={"name": "hijacked"}, headers=auth_header(powerless_user)
        )
        assert response.status_code == 403

    def test_powerless_user_cannot_delete(self, client, connections_user, powerless_user, auth_header):
        conn_id = client.post(
            "/connections", json=_payload(), headers=auth_header(connections_user)
        ).json()["id"]

        response = client.delete(f"/connections/{conn_id}", headers=auth_header(powerless_user))
        assert response.status_code == 403

    def test_powerless_user_cannot_test(self, client, connections_user, powerless_user, auth_header):
        conn_id = client.post(
            "/connections", json=_payload(), headers=auth_header(connections_user)
        ).json()["id"]

        response = client.post(f"/connections/{conn_id}/test", headers=auth_header(powerless_user))
        assert response.status_code == 403

    def test_powerless_user_cannot_refresh(self, client, connections_user, powerless_user, auth_header):
        conn_id = client.post(
            "/connections", json=_payload(), headers=auth_header(connections_user)
        ).json()["id"]

        response = client.post(f"/connections/{conn_id}/refresh", headers=auth_header(powerless_user))
        assert response.status_code == 403

    def test_powerless_user_cannot_read_schema(self, client, connections_user, powerless_user, auth_header):
        conn_id = client.post(
            "/connections", json=_payload(), headers=auth_header(connections_user)
        ).json()["id"]

        response = client.get(f"/connections/{conn_id}/schema", headers=auth_header(powerless_user))
        assert response.status_code == 403

    def test_unauthenticated_request_is_401(self, client):
        response = client.get("/connections")
        assert response.status_code == 401


class TestOwnership:
    """
    Connections are shared, admin-provisioned infrastructure, not a personal
    resource -- any user with connections:read can see and read (get/list/
    schema) any connection, since that's how it actually gets used (an admin
    sets one up, other roles query through it via chat). Ownership only
    restricts *mutating* a connection: update/delete/test are still
    owner-or-superuser only.
    """

    def test_non_owner_with_permission_can_get(self, client, connections_user, make_role, make_user, auth_header):
        owner_conn = client.post(
            "/connections", json=_payload(), headers=auth_header(connections_user)
        ).json()

        other_role = make_role(permission_codes=["connections:read", "connections:write", "connections:test"])
        other_user = make_user(roles=[other_role])

        response = client.get(f"/connections/{owner_conn['id']}", headers=auth_header(other_user))
        assert response.status_code == 200

    def test_non_owner_with_permission_cannot_update(self, client, connections_user, make_role, make_user, auth_header):
        owner_conn = client.post(
            "/connections", json=_payload(), headers=auth_header(connections_user)
        ).json()

        other_role = make_role(permission_codes=["connections:write"])
        other_user = make_user(roles=[other_role])

        response = client.patch(
            f"/connections/{owner_conn['id']}", json={"name": "stolen"}, headers=auth_header(other_user)
        )
        assert response.status_code == 403

    def test_non_owner_with_permission_cannot_delete(self, client, connections_user, make_role, make_user, auth_header):
        owner_conn = client.post(
            "/connections", json=_payload(), headers=auth_header(connections_user)
        ).json()

        other_role = make_role(permission_codes=["connections:write"])
        other_user = make_user(roles=[other_role])

        response = client.delete(f"/connections/{owner_conn['id']}", headers=auth_header(other_user))
        assert response.status_code == 403

    def test_non_owner_with_permission_cannot_test(self, client, connections_user, make_role, make_user, auth_header):
        owner_conn = client.post(
            "/connections", json=_payload(), headers=auth_header(connections_user)
        ).json()

        other_role = make_role(permission_codes=["connections:test"])
        other_user = make_user(roles=[other_role])

        response = client.post(f"/connections/{owner_conn['id']}/test", headers=auth_header(other_user))
        assert response.status_code == 403

    def test_owner_can_access_own_connection(self, client, connections_user, auth_header):
        conn_id = client.post(
            "/connections", json=_payload(), headers=auth_header(connections_user)
        ).json()["id"]

        response = client.get(f"/connections/{conn_id}", headers=auth_header(connections_user))
        assert response.status_code == 200

    def test_superuser_bypasses_ownership(self, client, connections_user, superuser, auth_header):
        owner_conn = client.post(
            "/connections", json=_payload(), headers=auth_header(connections_user)
        ).json()

        response = client.get(f"/connections/{owner_conn['id']}", headers=auth_header(superuser))
        assert response.status_code == 200

        response = client.patch(
            f"/connections/{owner_conn['id']}",
            json={"name": "renamed-by-admin"},
            headers=auth_header(superuser),
        )
        assert response.status_code == 200


class TestListScoping:
    def test_non_superuser_sees_all_connections(self, client, connections_user, make_role, make_user, auth_header):
        # Connections are shared platform infrastructure -- any connections:read
        # user sees every connection, not just ones they personally created.
        client.post("/connections", json=_payload(name="mine"), headers=auth_header(connections_user))

        other_role = make_role(permission_codes=["connections:read", "connections:write"])
        other_user = make_user(roles=[other_role])
        client.post("/connections", json=_payload(name="theirs"), headers=auth_header(other_user))

        response = client.get("/connections", headers=auth_header(connections_user))
        names = [c["name"] for c in response.json()]

        assert "mine" in names
        assert "theirs" in names

    def test_superuser_sees_all_connections(self, client, connections_user, superuser, auth_header):
        client.post("/connections", json=_payload(name="someones-conn"), headers=auth_header(connections_user))

        response = client.get("/connections", headers=auth_header(superuser))
        names = [c["name"] for c in response.json()]

        assert "someones-conn" in names
