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
    conn_id = client.post(
        "/connections", json=_connection_payload(target_db_params), headers=auth_header(user)
    ).json()["id"]
    client.post(f"/connections/{conn_id}/refresh", headers=auth_header(user))
    grant_tables(user, conn_id)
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

        from app.api.deps import get_table_access_service
        from app.repositories.execution_confirmation_repository import (
            ExecutionConfirmationRepository,
        )
        from app.repositories.role_repository import RoleRepository
        from app.repositories.schema_snapshot_repository import SchemaSnapshotRepository

        service = ExecutionService(
            connection_repository=DatabaseConnectionRepository(db_session),
            execution_repository=QueryExecutionRepository(db_session),
            audit_service=AuditService(AuditLogRepository(db_session)),
            table_access_service=get_table_access_service(
                db_session,
                RoleRepository(db_session),
                DatabaseConnectionRepository(db_session),
                SchemaSnapshotRepository(db_session),
            ),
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


class TestSelfCorrection:
    """
    One bounded round-trip when the database rejects a generated SELECT.

    The fake LLM server's response_queue is what makes this testable: the
    first answer is SQL the database will refuse, the second is the
    correction, and both go through a real HTTP round trip against a real
    Postgres, same as every other test here.
    """

    def _ready(self, client, auth_header, ai_user, superuser, target_db_params, fake_llm_server):
        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)
        client.post(
            "/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser)
        )
        return conn_id

    def test_rejected_select_is_corrected_and_executed(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server
    ):
        conn_id = self._ready(
            client, auth_header, ai_user, superuser, target_db_params, fake_llm_server
        )
        fake_llm_server["state"].response_queue = [
            json.dumps(
                {"sql": "SELECT no_such_column FROM customers", "explanation": "Lists customers."}
            ),
            json.dumps({"sql": "SELECT id, name FROM customers", "explanation": "Lists customers."}),
        ]

        response = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show me all customers."},
            headers=auth_header(ai_user),
        )

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "executed"
        assert body["execution"]["success"] is True
        # The caller is told the answer took two tries, and what failed.
        assert body["repair_attempts"] == 1
        assert body["original_sql"] == "SELECT no_such_column FROM customers"
        assert body["sql"] == "SELECT id, name FROM customers"

    def test_a_working_select_never_triggers_a_second_llm_call(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server
    ):
        """The repair path costs an LLM call; it must not fire on success."""
        conn_id = self._ready(
            client, auth_header, ai_user, superuser, target_db_params, fake_llm_server
        )
        fake_llm_server["state"].response_content = json.dumps(
            {"sql": "SELECT id, name FROM customers", "explanation": "Lists customers."}
        )
        before = fake_llm_server["state"].request_count

        body = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show me all customers."},
            headers=auth_header(ai_user),
        ).json()

        assert body["status"] == "executed"
        assert body["repair_attempts"] == 0
        assert body["original_sql"] is None
        assert fake_llm_server["state"].request_count - before == 1

    def test_the_repair_prompt_carries_the_failed_sql_and_the_db_error(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server
    ):
        """
        The whole point of the feature: the model has to actually see what
        the database said. A retry that just re-asks the same question is
        not self-correction.
        """
        conn_id = self._ready(
            client, auth_header, ai_user, superuser, target_db_params, fake_llm_server
        )
        fake_llm_server["state"].response_queue = [
            json.dumps({"sql": "SELECT no_such_column FROM customers", "explanation": "Lists."}),
            json.dumps({"sql": "SELECT id FROM customers", "explanation": "Lists."}),
        ]
        fake_llm_server["state"].request_bodies = []

        client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show me all customers."},
            headers=auth_header(ai_user),
        )

        assert len(fake_llm_server["state"].request_bodies) == 2
        repair_prompt = json.dumps(fake_llm_server["state"].request_bodies[1])
        assert "no_such_column" in repair_prompt
        # Postgres' own wording for the failure, carried through
        # ExecutionError.diagnostic().
        assert "does not exist" in repair_prompt
        # And the schema, so the model has something to correct *to*.
        assert "customers" in repair_prompt

    def test_on_a_large_database_the_repair_describes_the_table_that_failed(
        self,
        client,
        ai_user,
        superuser,
        auth_header,
        target_db_params,
        fake_llm_server,
        monkeypatch,
    ):
        # So small that only the best match is described.
        monkeypatch.setattr("app.ai.context.table_selection.MAX_SCHEMA_LENGTH", 1)
        conn_id = self._ready(
            client, auth_header, ai_user, superuser, target_db_params, fake_llm_server
        )
        fake_llm_server["state"].response_queue = [
            json.dumps({"sql": "SELECT no_such_column FROM orders", "explanation": "Lists."}),
            json.dumps({"sql": "SELECT id FROM orders", "explanation": "Lists."}),
        ]
        fake_llm_server["state"].request_bodies = []

        client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Which email signed up first?"},
            headers=auth_header(ai_user),
        )

        first, repair = (json.dumps(body) for body in fake_llm_server["state"].request_bodies)
        assert "public.customers (" in first and "public.orders (" not in first
        assert "public.orders (" in repair

    def test_a_correction_that_is_not_a_select_is_refused(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server, db_session
    ):
        """
        The security boundary of this feature.

        The first statement was a SELECT, so nothing was ever put in front of
        the user to confirm. If the model answers the repair with a DELETE,
        executing it would run a destructive statement with no confirmation
        step anywhere in its history. ai_user holds execution:execute, the
        blanket grant that covers DELETE, so the permission checker would
        allow this -- the scope guard is the only thing stopping it, which is
        exactly what this asserts.
        """
        from app.models.audit_log import AuditLog

        conn_id = self._ready(
            client, auth_header, ai_user, superuser, target_db_params, fake_llm_server
        )

        # Seed a row the rogue DELETE would destroy if it ran.
        tag = uuid.uuid4().hex[:8]
        email = f"repair-{tag}@example.com"
        fake_llm_server["state"].response_content = json.dumps(
            {
                "sql": f"INSERT INTO customers (email, name) VALUES ('{email}', 'Scope')",
                "explanation": "Adds a customer.",
            }
        )
        seed = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Add a customer."},
            headers=auth_header(ai_user),
        ).json()
        client.post(f"/ai/chat/{seed['message_id']}/confirm", headers=auth_header(ai_user))

        fake_llm_server["state"].response_queue = [
            json.dumps({"sql": "SELECT no_such_column FROM customers", "explanation": "Lists."}),
            json.dumps(
                {"sql": "DELETE FROM customers", "explanation": "Clearing the table instead."}
            ),
        ]

        response = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show me all customers."},
            headers=auth_header(ai_user),
        )

        # The caller gets the original SELECT's error, not a surprise DELETE.
        assert response.status_code == 400
        assert "no_such_column" in response.json()["detail"]

        abandoned = (
            db_session.query(AuditLog)
            .filter(AuditLog.event_type == "SQL_REPAIR_ABANDONED")
            .order_by(AuditLog.created_at.desc())
            .first()
        )
        assert abandoned is not None
        assert abandoned.event_metadata["reason"] == "not_a_select"

        # And the row is still there.
        fake_llm_server["state"].response_queue = []
        fake_llm_server["state"].response_content = json.dumps(
            {
                "sql": f"SELECT id FROM customers WHERE email = '{email}'",
                "explanation": "Finds the customer.",
            }
        )
        check = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Find that customer."},
            headers=auth_header(ai_user),
        ).json()
        assert check["execution"]["rows_affected"] == 1

    def test_model_declining_to_repair_returns_the_original_error(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server
    ):
        conn_id = self._ready(
            client, auth_header, ai_user, superuser, target_db_params, fake_llm_server
        )
        fake_llm_server["state"].response_queue = [
            json.dumps({"sql": "SELECT no_such_column FROM customers", "explanation": "Lists."}),
            json.dumps({"sql": "", "explanation": "That column isn't in this schema."}),
        ]

        response = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show me all customers."},
            headers=auth_header(ai_user),
        )

        # The database's complaint, not a 500 and not a cheerful empty result.
        assert response.status_code == 400
        assert "no_such_column" in response.json()["detail"]

    def test_repair_is_recorded_in_the_audit_trail(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server, db_session
    ):
        """
        A query that needed a second attempt is invisible from the outside
        once the corrected answer succeeds. It shouldn't be.
        """
        from app.models.audit_log import AuditLog
        from app.models.query_execution import ExecutionStatus, QueryExecution

        conn_id = self._ready(
            client, auth_header, ai_user, superuser, target_db_params, fake_llm_server
        )
        fake_llm_server["state"].response_queue = [
            json.dumps({"sql": "SELECT no_such_column FROM customers", "explanation": "Lists."}),
            json.dumps({"sql": "SELECT id FROM customers", "explanation": "Lists."}),
        ]

        body = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show me all customers."},
            headers=auth_header(ai_user),
        ).json()
        assert body["status"] == "executed"

        events = {
            log.event_type: log
            for log in db_session.query(AuditLog)
            .filter(AuditLog.event_type.in_(["SQL_REPAIR_ATTEMPTED", "SQL_REPAIR_SUCCEEDED"]))
            .all()
        }
        assert "SQL_REPAIR_ATTEMPTED" in events
        assert events["SQL_REPAIR_ATTEMPTED"].event_metadata["failed_sql"] == (
            "SELECT no_such_column FROM customers"
        )
        assert "SQL_REPAIR_SUCCEEDED" in events
        assert events["SQL_REPAIR_SUCCEEDED"].event_metadata["attempts"] == 1

        # Both attempts are in execution history -- the failure is not erased
        # by the correction that followed it.
        rows = (
            db_session.query(QueryExecution)
            .filter(QueryExecution.connection_id == uuid.UUID(conn_id))
            .all()
        )
        statuses = {row.status for row in rows}
        assert ExecutionStatus.ERROR in statuses
        assert ExecutionStatus.SUCCESS in statuses

    def test_a_failed_write_is_never_repaired(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server
    ):
        """
        Confirming binds the caller's approval to one exact statement.
        Substituting a corrected one afterwards would execute something they
        never saw, so the write path has no repair at all -- it fails.
        """
        conn_id = self._ready(
            client, auth_header, ai_user, superuser, target_db_params, fake_llm_server
        )
        fake_llm_server["state"].response_content = json.dumps(
            {"sql": "DELETE FROM no_such_table WHERE id = 1", "explanation": "Removes a row."}
        )

        deferred = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Remove that row."},
            headers=auth_header(ai_user),
        ).json()
        assert deferred["status"] == "confirmation_required"

        calls_before = fake_llm_server["state"].request_count
        response = client.post(
            f"/ai/chat/{deferred['message_id']}/confirm", headers=auth_header(ai_user)
        )

        assert response.status_code == 400
        # No second generation was even attempted.
        assert fake_llm_server["state"].request_count == calls_before

    def test_repair_can_be_switched_off(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server, monkeypatch
    ):
        from app.core.config import settings

        monkeypatch.setattr(settings, "sql_repair_enabled", False)

        conn_id = self._ready(
            client, auth_header, ai_user, superuser, target_db_params, fake_llm_server
        )
        fake_llm_server["state"].response_content = json.dumps(
            {"sql": "SELECT no_such_column FROM customers", "explanation": "Lists."}
        )
        calls_before = fake_llm_server["state"].request_count

        response = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show me all customers."},
            headers=auth_header(ai_user),
        )

        assert response.status_code == 400
        assert fake_llm_server["state"].request_count - calls_before == 1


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

    def test_forbidden_write_is_refused_before_it_is_previewed(
        self, client, superuser, make_role, make_user, auth_header, target_db_params, fake_llm_server
    ):
        """
        A preview really runs the statement and rolls it back, so it must not
        happen for someone who isn't allowed to run it. The sequence is the
        evidence: a rolled-back INSERT still consumes an id, so an untouched
        sequence means the statement never reached the database.
        """
        from sqlalchemy import create_engine, text

        role = make_role(
            permission_codes=[
                "connections:read",
                "connections:write",
                "connections:refresh",
                "ai:chat",
                "conversations:read",
                "conversations:write",
                "execution:select",
            ]
        )
        user = make_user(roles=[role])
        conn_id = _make_ready_connection(client, auth_header, user, target_db_params)
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))
        fake_llm_server["state"].response_content = json.dumps(
            {
                "sql": f"INSERT INTO customers (email) VALUES ('{uuid.uuid4().hex}@example.com')",
                "explanation": "Adds a customer.",
            }
        )

        target = create_engine(
            "postgresql+psycopg://{username}:{password}@{host}:{port}/{database}".format(
                **target_db_params
            )
        )

        def sequence_state():
            with target.connect() as conn:
                return tuple(
                    conn.execute(text("SELECT last_value, is_called FROM customers_id_seq")).one()
                )

        try:
            before = sequence_state()
            response = client.post(
                "/ai/chat",
                json={"connection_id": conn_id, "message": "Add a customer."},
                headers=auth_header(user),
            )
            after = sequence_state()
        finally:
            target.dispose()

        assert response.status_code == 403
        assert response.json()["detail"] == (
            "You don't have permission to add data. Ask an administrator if you need access."
        )
        assert after == before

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


class TestJudgePlace:
    """Where the future judge model sits: after the permission checks, before the database."""

    @pytest.fixture
    def judged(self, monkeypatch):
        """Records what the judge is asked. It answers with ``judged.verdict``."""
        from types import SimpleNamespace

        from app.ai.judge import SQLJudge, Verdict

        seen = SimpleNamespace(calls=[], verdict=Verdict.RUN)

        def judge(self, *, question, sql):
            seen.calls.append((question, sql))
            return seen.verdict

        monkeypatch.setattr(SQLJudge, "judge", judge)
        return seen

    def _ask(self, client, auth_header, user, conn_id, question):
        return client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": question},
            headers=auth_header(user),
        )

    def _ready(self, client, auth_header, user, superuser, target_db_params, fake_llm_server, *sqls):
        conn_id = _make_ready_connection(client, auth_header, user, target_db_params)
        client.post(
            "/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser)
        )
        fake_llm_server["state"].response_queue = [
            json.dumps({"sql": sql, "explanation": "An answer."}) for sql in sqls
        ]
        return conn_id

    def test_nothing_reaches_the_database_unless_the_verdict_is_run(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server, judged,
        monkeypatch,
    ):
        from app.ai.judge import Verdict
        from app.services.execution_service import ExecutionService

        reached = []
        monkeypatch.setattr(ExecutionService, "execute_sql", lambda *a, **k: reached.append("execute"))
        monkeypatch.setattr(ExecutionService, "preview_write", lambda *a, **k: reached.append("preview"))
        conn_id = self._ready(
            client, auth_header, ai_user, superuser, target_db_params, fake_llm_server,
            "SELECT id FROM customers",
            "DELETE FROM customers",
        )

        for verdict in (Verdict.CLARIFY, Verdict.REFUSE):
            judged.verdict = verdict
            with pytest.raises(NotImplementedError):
                self._ask(client, auth_header, ai_user, conn_id, "Do something.")

        assert len(judged.calls) == 2
        assert reached == []

    def test_a_write_is_judged_once_and_not_again_on_confirm(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server, judged
    ):
        sql = "DELETE FROM customers WHERE id = -1"
        conn_id = self._ready(
            client, auth_header, ai_user, superuser, target_db_params, fake_llm_server, sql
        )

        body = self._ask(client, auth_header, ai_user, conn_id, "Delete customer -1.").json()
        assert body["status"] == "confirmation_required"
        confirmed = client.post(
            f"/ai/chat/{body['message_id']}/confirm", headers=auth_header(ai_user)
        )

        assert confirmed.json()["status"] == "executed"
        assert judged.calls == [("Delete customer -1.", sql)]

    def test_a_corrected_statement_is_judged_against_the_original_question(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server, judged
    ):
        conn_id = self._ready(
            client, auth_header, ai_user, superuser, target_db_params, fake_llm_server,
            "SELECT no_such_column FROM customers",
            "SELECT id FROM customers",
        )

        body = self._ask(client, auth_header, ai_user, conn_id, "Show customers.").json()

        assert body["status"] == "executed"
        assert judged.calls == [
            ("Show customers.", "SELECT no_such_column FROM customers"),
            ("Show customers.", "SELECT id FROM customers"),
        ]

    def test_forbidden_sql_is_refused_without_asking_the_judge(
        self, client, make_role, make_user, superuser, auth_header, target_db_params,
        fake_llm_server, judged,
    ):
        role = make_role(
            permission_codes=[
                "connections:read",
                "connections:write",
                "connections:refresh",
                "ai:chat",
                "conversations:read",
                "conversations:write",
                "execution:select",
            ]
        )
        user = make_user(roles=[role])
        conn_id = self._ready(
            client, auth_header, user, superuser, target_db_params, fake_llm_server,
            "DELETE FROM customers",
            "SELECT * FROM orders",
        )
        client.put(
            f"/roles/{role.id}/table-access/{conn_id}",
            json={"tables": [{"schema_name": "public", "table_name": "customers"}]},
            headers=auth_header(superuser),
        )

        # Not allowed to delete, then not allowed to use that table.
        assert self._ask(client, auth_header, user, conn_id, "Delete all.").status_code == 403
        assert self._ask(client, auth_header, user, conn_id, "Show orders.").status_code == 403
        assert judged.calls == []


class TestAuditTrailAnswersWhoAskedWhat:
    """
    The audit log has to stand on its own: a user can delete their chat, and
    the question must not disappear with it.
    """

    @staticmethod
    def _events(db_session, user):
        from app.models.audit_log import AuditLog

        rows = db_session.query(AuditLog).filter(AuditLog.actor_id == user.id).all()
        return {row.event_type: row for row in rows}

    def test_question_and_sql_survive_deleting_the_chat(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server, db_session
    ):
        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))
        sql = "SELECT id, name FROM customers"
        fake_llm_server["state"].response_content = json.dumps({"sql": sql, "explanation": "x"})

        body = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Who are our customers?"},
            headers=auth_header(ai_user),
        ).json()
        deleted = client.delete(
            f"/conversations/{body['conversation_id']}", headers=auth_header(ai_user)
        )
        assert deleted.status_code == 204

        events = self._events(db_session, ai_user)
        assert events["CHAT_CREATED"].event_metadata["question"] == "Who are our customers?"
        generated, executed = events["SQL_GENERATED"], events["QUERY_EXECUTED"]
        assert generated.event_metadata["question"] == "Who are our customers?"
        assert executed.event_metadata["sql"] == sql
        # What ties the question to the statement that ran.
        assert executed.event_metadata["message_id"] == str(generated.resource_id)

    def test_question_is_recorded_when_no_sql_could_be_generated(
        self, client, ai_user, superuser, auth_header, target_db_params, fake_llm_server, db_session
    ):
        conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))
        fake_llm_server["state"].response_content = '{"sql": "SELECT'

        response = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Who are our customers?"},
            headers=auth_header(ai_user),
        )
        assert response.status_code == 502
        events = self._events(db_session, ai_user)
        assert events["CHAT_CREATED"].event_metadata["question"] == "Who are our customers?"
        db_session.expire_all()
        chats = client.get("/conversations", headers=auth_header(ai_user)).json()
        chat = client.get(f"/conversations/{chats[0]['id']}", headers=auth_header(ai_user)).json()
        assert [m["content"] for m in chat["messages"]] == [
            "Who are our customers?",
            "Something went wrong while answering that. Please try again.",
        ]
        failed = events["SQL_GENERATION_FAILED"].event_metadata
        assert failed["question"] == "Who are our customers?"
        assert "not valid JSON" in failed["reason"]
        # The reason is for whoever reads the audit log, not the person asking.
        assert response.json()["detail"] == (
            "Something went wrong while answering that. Please try again."
        )

    def test_a_refused_statement_is_recorded(
        self, client, superuser, make_role, make_user, auth_header, target_db_params, fake_llm_server, db_session
    ):
        role = make_role(
            permission_codes=[
                "connections:read",
                "connections:write",
                "connections:refresh",
                "ai:chat",
                "execution:select",
            ]
        )
        user = make_user(roles=[role])
        conn_id = _make_ready_connection(client, auth_header, user, target_db_params)
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))
        fake_llm_server["state"].response_content = json.dumps(
            {"sql": "DELETE FROM customers", "explanation": "x"}
        )

        response = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Delete every customer."},
            headers=auth_header(user),
        )
        assert response.status_code == 403

        events = self._events(db_session, user)
        denied = events["PERMISSION_DENIED"]
        assert denied.event_metadata == {
            "message_id": str(events["SQL_GENERATED"].resource_id),
            "statement_type": "DELETE",
            "required_permission": "execution:delete",
            "sql": "DELETE FROM customers",
        }
        assert str(denied.resource_id) == conn_id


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
        fake_llm_server["state"].response_content = '{"sql": "SELECT'
        client.post("/ai/providers", json=_provider_payload(fake_llm_server), headers=auth_header(superuser))

        response = client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": "Show all customers."},
            headers=auth_header(ai_user),
        )
        assert response.status_code == 502
