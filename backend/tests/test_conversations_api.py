"""
CRUD, RBAC, and ownership tests for /conversations.

Conversations are created implicitly via /ai/chat (there is no
POST /conversations), so these tests drive a chat turn through the fake LLM
server to produce a conversation to then list/get/delete.
"""

import uuid


def _connection_payload(target_db_params, **overrides):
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


def _provider_payload(fake_llm_server, **overrides):
    payload = {
        "name": f"provider-{uuid.uuid4().hex[:10]}",
        "provider_type": "openai_compatible",
        "base_url": fake_llm_server["base_url"],
        "model": "fake-model-v1",
        "is_active": True,
    }
    payload.update(overrides)
    return payload


def _start_conversation(client, auth_header, user, superuser, target_db_params, fake_llm_server):
    """Creates a connection + active provider, then sends one chat turn."""
    conn_id = client.post(
        "/connections", json=_connection_payload(target_db_params), headers=auth_header(user)
    ).json()["id"]
    client.post(f"/connections/{conn_id}/refresh", headers=auth_header(user))
    client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))

    chat_resp = client.post(
        "/ai/chat",
        json={"connection_id": conn_id, "message": "Show me the top customers."},
        headers=auth_header(user),
    )
    assert chat_resp.status_code == 200, chat_resp.text
    return chat_resp.json()["conversation_id"], conn_id


class TestReadAndList:
    def test_list_includes_created_conversation(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server
    ):
        conversation_id, _ = _start_conversation(client, auth_header, ai_user, superuser, target_db_params, fake_llm_server)

        response = client.get("/conversations", headers=auth_header(ai_user))

        assert response.status_code == 200
        ids = [c["id"] for c in response.json()]
        assert conversation_id in ids

    def test_get_by_id_returns_messages(self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server):
        conversation_id, conn_id = _start_conversation(
            client, auth_header, ai_user, superuser, target_db_params, fake_llm_server
        )

        response = client.get(f"/conversations/{conversation_id}", headers=auth_header(ai_user))

        assert response.status_code == 200
        body = response.json()
        assert body["id"] == conversation_id
        assert body["connection_id"] == conn_id
        roles = [m["role"] for m in body["messages"]]
        assert roles == ["user", "assistant"]
        assert body["messages"][0]["content"] == "Show me the top customers."
        assert body["messages"][1]["generated_sql"] == "SELECT 1;"

    def test_get_nonexistent_id_is_404(self, client, ai_user, auth_header):
        response = client.get(f"/conversations/{uuid.uuid4()}", headers=auth_header(ai_user))
        assert response.status_code == 404


class TestDelete:
    def test_delete_then_get_is_404(self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server):
        conversation_id, _ = _start_conversation(client, auth_header, ai_user, superuser, target_db_params, fake_llm_server)

        delete_resp = client.delete(f"/conversations/{conversation_id}", headers=auth_header(ai_user))
        assert delete_resp.status_code == 204

        get_resp = client.get(f"/conversations/{conversation_id}", headers=auth_header(ai_user))
        assert get_resp.status_code == 404

    def test_delete_nonexistent_is_404(self, client, ai_user, auth_header):
        response = client.delete(f"/conversations/{uuid.uuid4()}", headers=auth_header(ai_user))
        assert response.status_code == 404


class TestOwnershipAndPermissions:
    def test_non_owner_with_permission_cannot_get(
        self, client, ai_user, superuser, make_role, make_user, auth_header, target_db_params, fake_llm_server
    ):
        conversation_id, _ = _start_conversation(client, auth_header, ai_user, superuser, target_db_params, fake_llm_server)

        other_role = make_role(permission_codes=["conversations:read"])
        other_user = make_user(roles=[other_role])

        response = client.get(f"/conversations/{conversation_id}", headers=auth_header(other_user))
        assert response.status_code == 403

    def test_non_owner_with_permission_cannot_delete(
        self, client, ai_user, superuser, make_role, make_user, auth_header, target_db_params, fake_llm_server
    ):
        conversation_id, _ = _start_conversation(client, auth_header, ai_user, superuser, target_db_params, fake_llm_server)

        other_role = make_role(permission_codes=["conversations:write"])
        other_user = make_user(roles=[other_role])

        response = client.delete(f"/conversations/{conversation_id}", headers=auth_header(other_user))
        assert response.status_code == 403

    def test_non_superuser_only_sees_own_conversations(
        self, client, ai_user, superuser, make_role, make_user, auth_header, target_db_params, fake_llm_server
    ):
        _start_conversation(client, auth_header, ai_user, superuser, target_db_params, fake_llm_server)

        other_role = make_role(
            permission_codes=[
                "connections:read",
                "connections:write",
                "connections:refresh",
                "ai:chat",
                "conversations:read",
                "execution:execute",
            ]
        )
        other_user = make_user(roles=[other_role])
        other_conversation_id, _ = _start_conversation(
            client, auth_header, other_user, superuser, target_db_params, fake_llm_server
        )

        response = client.get("/conversations", headers=auth_header(other_user))
        ids = [c["id"] for c in response.json()]

        assert other_conversation_id in ids
        assert all(c["user_id"] == str(other_user.id) for c in response.json())

    def test_superuser_bypasses_ownership(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server
    ):
        conversation_id, _ = _start_conversation(client, auth_header, ai_user, superuser, target_db_params, fake_llm_server)

        response = client.get(f"/conversations/{conversation_id}", headers=auth_header(superuser))
        assert response.status_code == 200

    def test_powerless_user_cannot_list(self, client, powerless_user, auth_header):
        response = client.get("/conversations", headers=auth_header(powerless_user))
        assert response.status_code == 403

    def test_unauthenticated_request_is_401(self, client):
        response = client.get("/conversations")
        assert response.status_code == 401
