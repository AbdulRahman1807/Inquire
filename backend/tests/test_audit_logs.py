import uuid
from datetime import datetime, timezone

from app.models.audit_log import AuditLog


def _make_log(
    db_session, *, event_type="TEST_EVENT", actor_id=None, resource_id=None, metadata=None, created_at=None
):
    log = AuditLog(
        event_type=event_type,
        actor_id=actor_id,
        resource_id=resource_id,
        event_metadata=metadata or {},
    )
    if created_at is not None:
        # Postgres' now() is fixed for the whole transaction, so rows
        # created back-to-back inside one test would otherwise get an
        # identical created_at -- set it explicitly to test ordering.
        log.created_at = created_at
    db_session.add(log)
    db_session.commit()
    db_session.refresh(log)
    return log


class TestAuditLogsAuth:
    def test_unauthenticated_request_is_401(self, client):
        response = client.get("/audit-logs")
        assert response.status_code == 401

    def test_powerless_user_cannot_list(self, client, powerless_user, auth_header):
        response = client.get("/audit-logs", headers=auth_header(powerless_user))
        assert response.status_code == 403


class TestAuditLogsList:
    def test_superuser_can_list(self, client, superuser, auth_header, db_session):
        _make_log(db_session, event_type="CHAT_CREATED")

        response = client.get("/audit-logs", headers=auth_header(superuser))
        assert response.status_code == 200
        body = response.json()
        assert body["total"] >= 1
        assert any(item["event_type"] == "CHAT_CREATED" for item in body["items"])

    def test_user_with_audit_read_can_list(self, client, make_role, make_user, auth_header, db_session):
        _make_log(db_session, event_type="SQL_GENERATED")

        role = make_role(permission_codes=["audit:read"])
        user = make_user(roles=[role])

        response = client.get("/audit-logs", headers=auth_header(user))
        assert response.status_code == 200

    def test_most_recent_first(self, client, superuser, auth_header, db_session):
        first = _make_log(
            db_session, event_type="FIRST_EVENT", created_at=datetime(2020, 1, 1, tzinfo=timezone.utc)
        )
        second = _make_log(
            db_session, event_type="SECOND_EVENT", created_at=datetime(2020, 1, 2, tzinfo=timezone.utc)
        )

        response = client.get("/audit-logs", headers=auth_header(superuser))
        ids = [item["id"] for item in response.json()["items"]]

        assert ids.index(str(second.id)) < ids.index(str(first.id))

    def test_pagination_respects_limit(self, client, superuser, auth_header, db_session):
        for _ in range(3):
            _make_log(db_session)

        response = client.get("/audit-logs?limit=2", headers=auth_header(superuser))
        body = response.json()

        assert len(body["items"]) == 2
        assert body["limit"] == 2
        assert body["total"] >= 3

    def test_event_metadata_and_actor_are_returned(self, client, superuser, auth_header, db_session):
        actor_id = superuser.id
        resource_id = uuid.uuid4()
        _make_log(
            db_session,
            event_type="SQL_VALIDATED",
            actor_id=actor_id,
            resource_id=resource_id,
            metadata={"is_valid": True, "statement_type": "SELECT"},
        )

        response = client.get("/audit-logs", headers=auth_header(superuser))
        item = next(i for i in response.json()["items"] if i["event_type"] == "SQL_VALIDATED")

        assert item["actor_id"] == str(actor_id)
        assert item["resource_id"] == str(resource_id)
        assert item["event_metadata"] == {"is_valid": True, "statement_type": "SELECT"}
