"""
Initial-administrator bootstrap: exercises bootstrap_first_superuser
directly against a real transactional db_session (not through the app's
lifespan/TestClient, which would use its own engine-bound session outside
the per-test rollback and leak a real row into the shared test database).
"""

import logging

from app.core.bootstrap import bootstrap_first_superuser
from app.core.config import settings
from app.repositories.role_repository import RoleRepository
from app.repositories.user_repository import UserRepository


def _set_bootstrap_env(monkeypatch, *, email=None, password=None, name=None):
    monkeypatch.setattr(settings, "first_superuser_email", email)
    monkeypatch.setattr(settings, "first_superuser_password", password)
    monkeypatch.setattr(settings, "first_superuser_name", name)


class TestCreatesWhenNoneExists:
    def test_creates_superuser_with_expected_fields(self, db_session, monkeypatch):
        _set_bootstrap_env(
            monkeypatch, email="admin@example.com", password="ChangeMe123!", name="Administrator"
        )

        bootstrap_first_superuser(db_session)

        user = UserRepository(db_session).get_by_email("admin@example.com")
        assert user is not None
        assert user.is_superuser is True
        assert user.full_name == "Administrator"
        assert user.is_active is True

    def test_assigns_admin_role(self, db_session, monkeypatch):
        _set_bootstrap_env(
            monkeypatch, email="admin@example.com", password="ChangeMe123!", name="Administrator"
        )

        bootstrap_first_superuser(db_session)

        user = UserRepository(db_session).get_by_email("admin@example.com")
        role_names = {role.name for role in user.roles}
        assert "admin" in role_names

    def test_logs_success_without_ever_logging_the_password(self, db_session, monkeypatch, caplog):
        _set_bootstrap_env(
            monkeypatch, email="admin@example.com", password="super-secret-do-not-log", name="Administrator"
        )

        with caplog.at_level(logging.INFO):
            bootstrap_first_superuser(db_session)

        messages = [record.getMessage() for record in caplog.records]
        assert any("admin@example.com" in m for m in messages)
        assert any("created successfully" in m.lower() for m in messages)
        assert not any("super-secret-do-not-log" in m for m in messages)

    def test_password_is_hashed_not_stored_in_plaintext(self, db_session, monkeypatch):
        _set_bootstrap_env(
            monkeypatch, email="admin@example.com", password="ChangeMe123!", name="Administrator"
        )

        bootstrap_first_superuser(db_session)

        user = UserRepository(db_session).get_by_email("admin@example.com")
        assert user.password_hash != "ChangeMe123!"
        assert "ChangeMe123!" not in user.password_hash


class TestNoopWhenSuperuserAlreadyExists:
    def test_does_not_create_a_second_superuser(self, db_session, make_user, monkeypatch):
        make_user(email="existing-admin@example.com", is_superuser=True)
        _set_bootstrap_env(
            monkeypatch, email="new-admin@example.com", password="ChangeMe123!", name="New Admin"
        )

        bootstrap_first_superuser(db_session)

        assert UserRepository(db_session).get_by_email("new-admin@example.com") is None

    def test_logs_skip_message(self, db_session, make_user, monkeypatch, caplog):
        make_user(is_superuser=True)
        _set_bootstrap_env(
            monkeypatch, email="new-admin@example.com", password="ChangeMe123!", name="New Admin"
        )

        with caplog.at_level(logging.INFO):
            bootstrap_first_superuser(db_session)

        messages = [record.getMessage() for record in caplog.records]
        assert any("already exists" in m.lower() for m in messages)
        assert any("skipping" in m.lower() for m in messages)


class TestNoopWhenEnvVarsMissing:
    def test_all_missing_creates_nothing(self, db_session, monkeypatch):
        _set_bootstrap_env(monkeypatch)  # all None

        bootstrap_first_superuser(db_session)

        assert not UserRepository(db_session).exists_superuser()

    def test_partially_missing_creates_nothing(self, db_session, monkeypatch):
        # Password missing -- should not partially bootstrap.
        _set_bootstrap_env(monkeypatch, email="admin@example.com", password=None, name="Administrator")

        bootstrap_first_superuser(db_session)

        assert not UserRepository(db_session).exists_superuser()

    def test_does_not_touch_role_repository_when_skipped(self, db_session, monkeypatch):
        """No env vars -> no user created -> nothing to assign a role to."""
        _set_bootstrap_env(monkeypatch)

        bootstrap_first_superuser(db_session)

        admin_role = RoleRepository(db_session).get_by_name("admin")
        assert admin_role is not None  # seeded by migration
        assert admin_role.users == []  # but nobody's been assigned it
