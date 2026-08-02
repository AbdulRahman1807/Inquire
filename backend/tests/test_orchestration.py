"""
Phase 6 -- End-to-End Query Orchestration.

Covers the full chat -> generate -> validate -> confirm-or-execute -> audit
pipeline, exposed entirely through POST /ai/chat and
POST /ai/chat/{message_id}/confirm (no separate "orchestration" API).

Hits a real scratch "customer" Postgres database (see conftest.target_db_params)
and a real local HTTP server speaking the OpenAI chat-completions schema
(fake_llm_server) -- no mocks, consistent with this project's testing style.
"""

import json
import uuid

import pytest

from app.runtime.classifier import StatementType
from app.runtime.confirmation import requires_confirmation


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
    conn_id = client.post(
        "/connections", json=_connection_payload(target_db_params), headers=auth_header(user)
    ).json()["id"]
    client.post(f"/connections/{conn_id}/refresh", headers=auth_header(user))
    return conn_id


class TestConfirmationClassification:
    """Pure unit tests -- no DB, no HTTP."""

    def test_select_does_not_require_confirmation(self):
        assert requires_confirmation(StatementType.SELECT) is False

    def test_insert_requires_confirmation(self):
        assert requires_confirmation(StatementType.INSERT) is True

    def test_update_requires_confirmation(self):
        assert requires_confirmation(StatementType.UPDATE) is True

    def test_delete_requires_confirmation(self):
        assert requires_confirmation(StatementType.DELETE) is True

    def test_ddl_requires_confirmation(self):
        assert requires_confirmation(StatementType.DDL) is True

    def test_writable_cte_requires_confirmation(self):
        from app.runtime.classifier import classify

        sql = "WITH d AS (DELETE FROM customers RETURNING *) SELECT count(*) FROM d"
        assert requires_confirmation(classify(sql)) is True


class TestOrchestrationHappyPath:
    """SELECT executes immediately in the same /ai/chat call."""

    def test_select_executes_immediately_with_audit_trail(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server, db_session
    ):
        from app.models.audit_log import AuditLog
        from app.models.message import Message

        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)
        fake_llm_server["state"].response_content = json.dumps(
            {"sql": "SELECT id, name FROM customers", "explanation": "Lists all customers."}
        )
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))

        response = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show me all customers."},
            headers=auth_header(ai_user),
        )

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "executed"
        assert body["statement_type"] == "SELECT"
        assert body["execution"]["success"] is True
        assert body["execution"]["execution_id"] is not None

        message = db_session.get(Message, uuid.UUID(body["message_id"]))
        assert message.generated_sql == "SELECT id, name FROM customers"

        event_types = {
            log.event_type
            for log in db_session.query(AuditLog)
            .filter(AuditLog.resource_id == message.id)
            .all()
        }
        assert "SQL_GENERATED" in event_types
        assert "SQL_VALIDATED" in event_types
        # QUERY_EXECUTED is recorded against the connection_id, not the
        # message_id, by ExecutionService -- checked separately below.
        executed_events = (
            db_session.query(AuditLog)
            .filter(AuditLog.event_type == "QUERY_EXECUTED")
            .all()
        )
        assert any(
            e.event_metadata.get("message_id") == str(message.id) for e in executed_events
        )


class TestChatConfirmationPreview:
    """
    The chat flow is where the non-technical users are, so it's where the
    preview matters most: the SQL panel shows them a statement they were
    hired not to be able to read, and this shows them what it would do.
    """

    def test_delete_confirmation_includes_a_row_count(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server, db_session
    ):
        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)
        client.post(
            "/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser)
        )

        tag = uuid.uuid4().hex[:8]
        for n in range(2):
            fake_llm_server["state"].response_content = json.dumps(
                {
                    "sql": (
                        "INSERT INTO customers (email, name) VALUES "
                        f"('chat-{tag}-{n}@example.com', 'Preview {n}')"
                    ),
                    "explanation": "Adds a customer.",
                }
            )
            seed = client.post(
                "/ai/chat",
                json={"connection_id": conn_id, "message": "Add a customer."},
                headers=auth_header(ai_user),
            ).json()
            client.post(f"/ai/chat/{seed['message_id']}/confirm", headers=auth_header(ai_user))

        fake_llm_server["state"].response_content = json.dumps(
            {
                "sql": f"DELETE FROM customers WHERE email LIKE 'chat-{tag}%'",
                "explanation": "Removes the temporary customers.",
            }
        )
        body = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Remove those customers."},
            headers=auth_header(ai_user),
        ).json()

        assert body["status"] == "confirmation_required"
        assert body["preview"]["counted"] is True
        assert body["preview"]["rows_affected"] == 2
        assert body["preview"]["target_table"] == "customers"
        assert body["preview"]["summary"] == "This will remove 2 rows from customers."

        # Taking the preview must not have deleted anything -- confirming is
        # still a real decision at this point.
        confirmed = client.post(
            f"/ai/chat/{body['message_id']}/confirm", headers=auth_header(ai_user)
        ).json()
        assert confirmed["execution"]["rows_affected"] == 2

    def test_preview_row_count_is_recorded_in_the_audit_trail(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server, db_session
    ):
        """
        An auditor asking "what did they think they were approving?" needs
        the number the user was actually shown.
        """
        from app.models.audit_log import AuditLog

        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)
        client.post(
            "/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser)
        )
        fake_llm_server["state"].response_content = json.dumps(
            {
                "sql": "DELETE FROM customers WHERE email = 'audit-preview@example.com'",
                "explanation": "Removes a customer.",
            }
        )
        client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Remove that customer."},
            headers=auth_header(ai_user),
        )

        event = (
            db_session.query(AuditLog)
            .filter(AuditLog.event_type == "CONFIRMATION_REQUIRED")
            .order_by(AuditLog.created_at.desc())
            .first()
        )
        assert event is not None
        assert event.event_metadata["preview_rows_affected"] == 0
        assert event.event_metadata["preview_target_table"] == "customers"


class TestOrchestrationConfirmationFlow:
    """INSERT/UPDATE/DELETE defer to a second, explicit confirm call."""

    def test_delete_requires_confirmation_then_confirm_executes(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server, db_session
    ):
        from app.models.message import Message

        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)
        # Seed a row so the DELETE has something to affect.
        insert_id = str(uuid.uuid4())[:8]
        client.post(
            "/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser)
        )

        fake_llm_server["state"].response_content = json.dumps(
            {
                "sql": f"INSERT INTO customers (email, name) VALUES ('{insert_id}@example.com', 'Temp')",
                "explanation": "Adds a temporary customer.",
            }
        )
        seed_resp = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Add a temporary customer."},
            headers=auth_header(ai_user),
        ).json()
        assert seed_resp["status"] == "confirmation_required"
        confirm_seed = client.post(
            f"/ai/chat/{seed_resp['message_id']}/confirm", headers=auth_header(ai_user)
        )
        assert confirm_seed.status_code == 200
        assert confirm_seed.json()["status"] == "executed"

        # Now the actual DELETE under test.
        fake_llm_server["state"].response_content = json.dumps(
            {
                "sql": f"DELETE FROM customers WHERE email = '{insert_id}@example.com'",
                "explanation": "Removes the temporary customer.",
            }
        )
        response = client.post(
            "/ai/chat",
            json={
                "connection_id": conn_id,
                "conversation_id": seed_resp["conversation_id"],
                "message": "Remove that temporary customer.",
            },
            headers=auth_header(ai_user),
        )

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "confirmation_required"
        assert body["statement_type"] == "DELETE"
        assert body["execution"] is None

        message = db_session.get(Message, uuid.UUID(body["message_id"]))
        original_sql = message.generated_sql
        assert original_sql.startswith("DELETE FROM customers")

        # Not executed yet.
        confirm_resp = client.post(
            f"/ai/chat/{body['message_id']}/confirm", headers=auth_header(ai_user)
        )
        assert confirm_resp.status_code == 200
        confirmed_body = confirm_resp.json()
        assert confirmed_body["status"] == "executed"
        # Confirming never re-invokes the LLM -- the executed SQL is exactly
        # what was already persisted and shown to the caller.
        assert confirmed_body["sql"] == original_sql
        assert confirmed_body["execution"]["success"] is True

        # Double-execution guard.
        second_confirm = client.post(
            f"/ai/chat/{body['message_id']}/confirm", headers=auth_header(ai_user)
        )
        assert second_confirm.status_code == 409

    def test_duplicate_message_id_execution_raises_instead_of_double_running(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server, db_session
    ):
        """
        Proves the actual race-closing mechanism, not just the fast-path
        check. The sequential double-confirm guard (previous test) only
        shows that a SECOND confirm issued *after the first has already
        completed* is rejected by orchestration_service's
        get_latest_by_message_id lookup. It can't demonstrate a true race,
        where two concurrent requests both pass that lookup before either
        has written its execution record -- and this test harness's shared,
        SAVEPOINT-scoped db_session isn't thread-safe, so real concurrent
        HTTP requests aren't a usable way to simulate that here either.

        Instead, this calls ExecutionService.execute_sql() directly, twice,
        for the same message_id -- bypassing orchestration_service's
        pre-check entirely, exactly as if two concurrent requests had both
        already passed it. The only thing that can stop the second call
        from re-running the DELETE is the unique constraint on
        QueryExecution.message_id (see app/models/query_execution.py) and
        the IntegrityError -> MessageAlreadyExecutedError translation in
        ExecutionService.execute_sql -- if either regresses, this fails.
        """
        from app.models.message import Message
        from app.repositories.audit_log_repository import AuditLogRepository
        from app.repositories.database_connection_repository import DatabaseConnectionRepository
        from app.repositories.query_execution_repository import QueryExecutionRepository
        from app.schemas.execution import ExecuteRequest
        from app.schemas.sql_generation import SQLGenerationResult
        from app.services.audit_service import AuditService
        from app.services.exceptions import MessageAlreadyExecutedError
        from app.services.execution_service import ExecutionService

        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)
        insert_id = str(uuid.uuid4())[:8]
        client.post(
            "/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser)
        )

        fake_llm_server["state"].response_content = json.dumps(
            {
                "sql": f"INSERT INTO customers (email, name) VALUES ('{insert_id}@example.com', 'Temp')",
                "explanation": "Adds a temporary customer.",
            }
        )
        seed_resp = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Add a temporary customer."},
            headers=auth_header(ai_user),
        ).json()
        client.post(f"/ai/chat/{seed_resp['message_id']}/confirm", headers=auth_header(ai_user))

        fake_llm_server["state"].response_content = json.dumps(
            {
                "sql": f"DELETE FROM customers WHERE email = '{insert_id}@example.com'",
                "explanation": "Removes the temporary customer.",
            }
        )
        delete_resp = client.post(
            "/ai/chat",
            json={
                "connection_id": conn_id,
                "conversation_id": seed_resp["conversation_id"],
                "message": "Remove that temporary customer.",
            },
            headers=auth_header(ai_user),
        ).json()
        message_id = uuid.UUID(delete_resp["message_id"])
        message = db_session.get(Message, message_id)
        original_sql = message.generated_sql

        from app.repositories.execution_confirmation_repository import (
            ExecutionConfirmationRepository,
        )

        service = ExecutionService(
            connection_repository=DatabaseConnectionRepository(db_session),
            execution_repository=QueryExecutionRepository(db_session),
            audit_service=AuditService(AuditLogRepository(db_session)),
            confirmation_repository=ExecutionConfirmationRepository(db_session),
        )

        def make_request():
            return ExecuteRequest(
                sql_generation_result=SQLGenerationResult(sql=original_sql),
                message_id=message_id,
                granted_permissions={"execution:execute"},
            )

        # pre_confirmed=True because this simulates two concurrent requests
        # through /ai/chat/{message_id}/confirm, where the message_id is
        # itself the confirmation -- exactly what OrchestrationService passes
        # on that path. The point under test is the unique constraint, not
        # the confirmation gate.
        def execute():
            return service.execute_sql(
                uuid.UUID(conn_id), make_request(), current_user=ai_user, pre_confirmed=True
            )

        first = execute()
        assert first.success is True

        with pytest.raises(MessageAlreadyExecutedError):
            execute()


class TestOrchestrationPermissions:
    def test_powerless_user_cannot_chat(self, client, powerless_user, auth_header):
        response = client.post(
            "/ai/chat",
            json={"connection_id": str(uuid.uuid4()), "message": "hi"},
            headers=auth_header(powerless_user),
        )
        assert response.status_code == 403

    def test_ai_chat_without_execution_permission_is_403_on_select(
        self, client, superuser, make_role, make_user, auth_header, target_db_params, fake_llm_server
    ):
        # ai:chat but no execution:execute -- can generate, cannot execute.
        role = make_role(
            permission_codes=[
                "connections:read",
                "connections:write",
                "connections:refresh",
                "ai:chat",
                "conversations:read",
                "conversations:write",
            ]
        )
        user = make_user(roles=[role])
        conn_id = _make_ready_connection(client, auth_header, user, target_db_params)
        fake_llm_server["state"].response_content = json.dumps(
            {"sql": "SELECT 1", "explanation": "trivial"}
        )
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))

        response = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show me something."},
            headers=auth_header(user),
        )
        assert response.status_code == 403

    def test_confirm_on_someone_elses_conversation_is_403(
        self, client, ai_user, superuser, make_role, make_user, auth_header, target_db_params, fake_llm_server
    ):
        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))
        fake_llm_server["state"].response_content = json.dumps(
            {"sql": "UPDATE customers SET name = 'x'", "explanation": "Renames a customer."}
        )
        chat_resp = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Rename a customer."},
            headers=auth_header(ai_user),
        ).json()
        assert chat_resp["status"] == "confirmation_required"

        other_role = make_role(permission_codes=["ai:chat"])
        other_user = make_user(roles=[other_role])

        response = client.post(
            f"/ai/chat/{chat_resp['message_id']}/confirm", headers=auth_header(other_user)
        )
        assert response.status_code == 403


class TestOrchestrationErrorPaths:
    def test_confirm_nonexistent_message_is_404(self, client, ai_user, auth_header):
        response = client.post(
            f"/ai/chat/{uuid.uuid4()}/confirm", headers=auth_header(ai_user)
        )
        assert response.status_code == 404

    def test_malformed_llm_response_is_502(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server
    ):
        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)
        fake_llm_server["state"].response_content = "not json at all"
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))

        response = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show all customers."},
            headers=auth_header(ai_user),
        )
        assert response.status_code == 502
