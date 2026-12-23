"""
Full POST /ai/chat flow: Context Builder -> Prompt Builder -> LLM Provider
-> SQL Generator -> Persist Conversation + SQL -> Response.

Hits a real scratch "customer" Postgres database (see conftest.target_db_params)
for schema context, and a real local HTTP server speaking the OpenAI
chat-completions schema (fake_llm_server) for the provider call -- no mocks.
"""

import json
import uuid

from tests.grants import grant_tables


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
        "model": "gpt-4.1",
        "is_active": True,
    }
    payload.update(overrides)
    return payload


def _make_ready_connection(client, auth_header, user, target_db_params):
    """A connection whose schema has already been refreshed (snapshot exists)."""
    conn_id = client.post(
        "/connections", json=_connection_payload(target_db_params), headers=auth_header(user)
    ).json()["id"]
    client.post(f"/connections/{conn_id}/refresh", headers=auth_header(user))
    grant_tables(user, conn_id)
    return conn_id


class TestChatHappyPath:
    def test_chat_returns_expected_response_shape(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server
    ):
        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)
        fake_llm_server["state"].response_content = json.dumps(
            {
                "sql": (
                    "SELECT c.name, SUM(o.total) AS revenue FROM orders o "
                    "JOIN customers c ON o.customer_id = c.id "
                    "GROUP BY c.name ORDER BY revenue DESC LIMIT 10;"
                ),
                "explanation": "Aggregates revenue by customer and returns the top 10.",
            }
        )
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))

        response = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show the top 10 customers by revenue."},
            headers=auth_header(ai_user),
        )

        assert response.status_code == 200
        body = response.json()
        assert set(body.keys()) == {
            "conversation_id",
            "message_id",
            "sql",
            "explanation",
            "sql_explanation",
            "provider",
            "status",
            "statement_type",
            "execution",
            "preview",
            "repair_attempts",
            "original_sql",
        }
        assert body["sql"].startswith("SELECT c.name")
        assert body["explanation"] == "Aggregates revenue by customer and returns the top 10."
        assert body["provider"] == "gpt-4.1"
        # SELECT executes immediately as part of the orchestrated pipeline.
        assert body["status"] == "executed"
        assert body["statement_type"] == "SELECT"
        # A SELECT changes nothing, so there is nothing to preview.
        assert body["preview"] is None
        assert body["execution"]["success"] is True
        uuid.UUID(body["conversation_id"])
        uuid.UUID(body["message_id"])

    def test_chat_persists_conversation_and_both_messages(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server, db_session
    ):
        from app.models.conversation import Conversation
        from app.models.message import Message

        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))

        body = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show the top 10 customers by revenue."},
            headers=auth_header(ai_user),
        ).json()

        conversation = db_session.get(Conversation, uuid.UUID(body["conversation_id"]))
        assert conversation is not None
        assert str(conversation.user_id) == str(ai_user.id)
        assert str(conversation.connection_id) == conn_id

        messages = (
            db_session.query(Message)
            .filter(Message.conversation_id == conversation.id)
            .order_by(Message.created_at)
            .all()
        )
        assert len(messages) == 2
        assert messages[0].role.value == "user"
        assert messages[0].content == "Show the top 10 customers by revenue."
        assert messages[0].generated_sql is None
        assert messages[1].role.value == "assistant"
        assert messages[1].id == uuid.UUID(body["message_id"])
        assert messages[1].generated_sql == body["sql"]

    def test_follow_up_message_continues_same_conversation(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server
    ):
        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))

        first = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show all customers."},
            headers=auth_header(ai_user),
        ).json()

        second = client.post(
            "/ai/chat",
            json={
                "connection_id": conn_id,
                "conversation_id": first["conversation_id"],
                "message": "Now just the ones from New York.",
            },
            headers=auth_header(ai_user),
        ).json()

        assert second["conversation_id"] == first["conversation_id"]
        assert second["message_id"] != first["message_id"]

        detail = client.get(
            f"/conversations/{first['conversation_id']}", headers=auth_header(ai_user)
        ).json()
        assert len(detail["messages"]) == 4

    def test_unanswerable_question_persists_empty_sql(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server
    ):
        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)
        fake_llm_server["state"].response_content = json.dumps(
            {"sql": "", "explanation": "This can't be answered from the given schema."}
        )
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))

        response = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "What's the weather today?"},
            headers=auth_header(ai_user),
        )

        assert response.status_code == 200
        assert response.json()["sql"] == ""
        assert response.json()["status"] == "no_query"


class TestChatErrorPaths:
    def test_no_active_provider_is_400(self, client, ai_user, auth_header, target_db_params):
        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)

        response = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show all customers."},
            headers=auth_header(ai_user),
        )

        assert response.status_code == 400

    def test_no_schema_snapshot_is_404(self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server):
        conn_id = client.post(
            "/connections", json=_connection_payload(target_db_params), headers=auth_header(ai_user)
        ).json()["id"]  # not refreshed -- no snapshot yet
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))

        response = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show all customers."},
            headers=auth_header(ai_user),
        )

        assert response.status_code == 404

    def test_nonexistent_connection_is_404(self, client, ai_user, superuser, auth_header, fake_llm_server):
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))

        response = client.post(
            "/ai/chat",
            json={"connection_id": str(uuid.uuid4()), "message": "Show all customers."},
            headers=auth_header(ai_user),
        )

        assert response.status_code == 404

    def test_conversation_from_different_connection_is_400(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server
    ):
        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))
        conversation_id = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show all customers."},
            headers=auth_header(ai_user),
        ).json()["conversation_id"]

        other_conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)

        response = client.post(
            "/ai/chat",
            json={
                "connection_id": other_conn_id,
                "conversation_id": conversation_id,
                "message": "And the orders too.",
            },
            headers=auth_header(ai_user),
        )

        assert response.status_code == 400

    def test_llm_failure_is_502(self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server):
        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)
        fake_llm_server["state"].status_code = 500
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))

        response = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show all customers."},
            headers=auth_header(ai_user),
        )

        assert response.status_code == 502

    def test_malformed_llm_response_is_502(self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server):
        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)
        fake_llm_server["state"].response_content = '{"sql": "SELECT'
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))

        response = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show all customers."},
            headers=auth_header(ai_user),
        )

        assert response.status_code == 502

    def test_empty_message_is_422(self, client, ai_user, auth_header, target_db_params):
        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)

        response = client.post(
            "/ai/chat", json={"connection_id": conn_id, "message": ""}, headers=auth_header(ai_user)
        )
        assert response.status_code == 422


class TestChatPermissions:
    def test_powerless_user_cannot_chat(self, client, powerless_user, auth_header, target_db_params):
        response = client.post(
            "/ai/chat",
            json={"connection_id": str(uuid.uuid4()), "message": "Show all customers."},
            headers=auth_header(powerless_user),
        )
        assert response.status_code == 403

    def test_unauthenticated_request_is_401(self, client):
        response = client.post(
            "/ai/chat", json={"connection_id": str(uuid.uuid4()), "message": "hi"}
        )
        assert response.status_code == 401

    def test_non_owner_cannot_chat_on_someone_elses_connection(
        self, client, ai_user, superuser, make_role, make_user, auth_header, target_db_params, fake_llm_server
    ):
        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))

        other_role = make_role(permission_codes=["ai:chat"])
        other_user = make_user(roles=[other_role])

        response = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show all customers."},
            headers=auth_header(other_user),
        )
        assert response.status_code == 403
