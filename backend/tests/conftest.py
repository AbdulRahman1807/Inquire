"""
Shared pytest fixtures for the integration test suite.

These tests run against a REAL PostgreSQL database, not SQLite: the models
use Postgres-native enums and UUID columns, and Phase 2 already turned up a
real bug (SQLAlchemy Enum storing member *names* instead of `.value`) that a
SQLite-backed suite would never have caught. Point TEST_DATABASE_URL at a
throwaway Postgres database; the schema is built by running the real Alembic
migration chain once per test session, not by `Base.metadata.create_all()`,
so the migrations themselves are exercised too.

Each test runs inside a SAVEPOINT that's rolled back afterwards (the
standard SQLAlchemy "join a session into an external transaction" pattern),
so tests are isolated from each other without needing to recreate the schema
per test.
"""

import json
import os
import subprocess
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from cryptography.fernet import Fernet

# Must happen before any `app.*` import: app.core.config.settings is built
# once at import time, and explicit os.environ values take precedence over
# whatever `backend/.env` (the real dev/prod config) would otherwise supply.
BACKEND_DIR = Path(__file__).resolve().parent.parent

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://testuser:testpass@127.0.0.1:5599/inquire_platform_test",
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["JWT_SECRET"] = "test-jwt-secret-" + "x" * 40
# Neutralize bootstrap credentials from the real backend/.env -- otherwise
# the app's startup lifespan (which every TestClient triggers) bootstraps a
# real superuser into the test database using the developer's own dev
# credentials, permanently poisoning it for every bootstrap test (this row
# isn't inside any per-test SAVEPOINT, so it survives across test runs).
os.environ["FIRST_SUPERUSER_EMAIL"] = ""
os.environ["FIRST_SUPERUSER_PASSWORD"] = ""
os.environ["FIRST_SUPERUSER_NAME"] = ""
os.environ["ENCRYPTION_KEY"] = Fernet.generate_key().decode()
os.environ.setdefault("ENVIRONMENT", "development")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, event  # noqa: E402
from sqlalchemy.orm import Session as SQLAlchemySession  # noqa: E402

from app.auth.hashing import hash_password  # noqa: E402
from app.auth.tokens import create_access_token  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.permission import Permission  # noqa: E402
from app.models.role import Role  # noqa: E402
from app.models.user import User  # noqa: E402


# -- schema setup (once per test session) ------------------------------------


@pytest.fixture(scope="session", autouse=True)
def _migrated_test_database():
    """Run the real Alembic migration chain against the test database."""
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        check=True,
        env=os.environ.copy(),
    )
    yield


@pytest.fixture(scope="session")
def engine(_migrated_test_database):
    test_engine = create_engine(TEST_DATABASE_URL)
    yield test_engine
    test_engine.dispose()


# -- per-test transactional isolation -----------------------------------------


@pytest.fixture()
def db_session(engine):
    connection = engine.connect()
    outer_transaction = connection.begin()
    session = SQLAlchemySession(bind=connection, autoflush=False, expire_on_commit=False)

    nested = connection.begin_nested()

    @event.listens_for(session, "after_transaction_end")
    def _restart_savepoint(sess, transaction):
        nonlocal nested
        if not nested.is_active:
            nested = connection.begin_nested()

    yield session

    session.close()
    outer_transaction.rollback()
    connection.close()


@pytest.fixture()
def client(db_session):
    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


# -- domain object factories ---------------------------------------------------


@pytest.fixture()
def make_user(db_session):
    def _make_user(*, email: str | None = None, is_superuser: bool = False, roles: list[Role] | None = None) -> User:
        user = User(
            email=email or f"user-{uuid.uuid4().hex[:10]}@example.com",
            full_name="Test User",
            password_hash=hash_password("password123"),
            is_superuser=is_superuser,
        )
        if roles:
            user.roles = roles
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        return user

    return _make_user


@pytest.fixture()
def make_role(db_session):
    def _make_role(*, name: str | None = None, permission_codes: list[str] | None = None) -> Role:
        permissions = []
        if permission_codes:
            permissions = list(
                db_session.query(Permission).filter(Permission.code.in_(permission_codes))
            )
        role = Role(
            name=name or f"role-{uuid.uuid4().hex[:10]}",
            description="Test role",
            permissions=permissions,
        )
        db_session.add(role)
        db_session.commit()
        db_session.refresh(role)
        return role

    return _make_role


@pytest.fixture()
def auth_header():
    def _auth_header(user: User) -> dict[str, str]:
        token = create_access_token(subject=user.id)
        return {"Authorization": f"Bearer {token}"}

    return _auth_header


@pytest.fixture()
def superuser(make_user) -> User:
    return make_user(is_superuser=True)


@pytest.fixture()
def connections_user(make_user, make_role) -> User:
    """A non-superuser with full connections:* permissions but no special ownership."""
    role = make_role(
        name=f"connections-user-{uuid.uuid4().hex[:6]}",
        permission_codes=["connections:read", "connections:write", "connections:test", "connections:refresh"],
    )
    return make_user(roles=[role])


@pytest.fixture()
def powerless_user(make_user) -> User:
    """An authenticated user with zero permissions (mirrors the default "member" role)."""
    return make_user()


@pytest.fixture()
def providers_user(make_user, make_role) -> User:
    """A non-superuser with full ai:providers:* permissions."""
    role = make_role(
        name=f"providers-user-{uuid.uuid4().hex[:6]}",
        permission_codes=["ai:providers:read", "ai:providers:write"],
    )
    return make_user(roles=[role])


@pytest.fixture()
def ai_user(make_user, make_role) -> User:
    """
    A non-superuser with connections:*, ai:chat/conversations:*, and
    execution:execute permissions -- since /ai/chat now executes SELECTs
    immediately as part of the orchestrated pipeline (Phase 6), a user who
    can chat must also be able to execute.
    """
    role = make_role(
        name=f"ai-user-{uuid.uuid4().hex[:6]}",
        permission_codes=[
            "connections:read",
            "connections:write",
            "connections:test",
            "connections:refresh",
            "ai:chat",
            "conversations:read",
            "conversations:write",
            "execution:execute",
        ],
    )
    return make_user(roles=[role])


# -- the connector's test target: a second, real scratch "customer" database --


@pytest.fixture(scope="session")
def target_db_params() -> dict:
    return {
        "host": os.environ.get("TEST_TARGET_DB_HOST", "127.0.0.1"),
        "port": int(os.environ.get("TEST_TARGET_DB_PORT", "5599")),
        "database": os.environ.get("TEST_TARGET_DB_NAME", "inquire_customer_test"),
        "username": os.environ.get("TEST_TARGET_DB_USER", "testuser"),
        "password": os.environ.get("TEST_TARGET_DB_PASSWORD", "testpass"),
    }


@pytest.fixture(scope="session", autouse=True)
def _target_db_schema(target_db_params):
    """
    Self-provision the "customer" database's schema so the discovery tests
    don't depend on it having been set up out-of-band. Requires the target
    database itself to already exist (creating databases needs a connection
    to a different database, so that one step is on the operator -- see the
    module docstring / README note on running this suite).
    """
    from sqlalchemy import create_engine, text

    url = (
        f"postgresql+psycopg://{target_db_params['username']}:{target_db_params['password']}"
        f"@{target_db_params['host']}:{target_db_params['port']}/{target_db_params['database']}"
    )
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS orders CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS customers CASCADE"))
        conn.execute(
            text(
                """
                CREATE TABLE customers (
                    id SERIAL PRIMARY KEY,
                    email VARCHAR(255) UNIQUE NOT NULL,
                    name VARCHAR(255)
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE orders (
                    id SERIAL PRIMARY KEY,
                    customer_id INTEGER REFERENCES customers(id),
                    total NUMERIC(10, 2) NOT NULL
                )
                """
            )
        )
    engine.dispose()
    yield


# -- a real MySQL target, for verifying the MySQL dialect's claims -------------
#
# app/runtime/dialects declares what each database can guarantee, and a
# declaration that has only been read out of documentation is not a
# verification. These fixtures are what let tests/test_dialect_mysql.py check
# MySQL's claims against a real server -- including the negative ones, which
# are the ones that matter: that its timeout does NOT bound a write, and that
# a MyISAM table does NOT roll back.
#
# Unlike the PostgreSQL fixtures above, these SKIP rather than fail when no
# server is reachable. PostgreSQL is required to run this suite at all;
# MySQL is an additional verification, and making every contributor stand one
# up to run any test would be a poor trade. The cost is that a skipped run
# proves nothing -- which is why the skip reason says so plainly.


def _mysql_url(database: str = "") -> str:
    user = os.environ.get("TEST_MYSQL_USER", "inquire_test")
    password = os.environ.get("TEST_MYSQL_PASSWORD", "Inquire_Test1")
    host = os.environ.get("TEST_MYSQL_HOST", "127.0.0.1")
    port = os.environ.get("TEST_MYSQL_PORT", "3306")
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}"


@pytest.fixture(scope="session")
def mysql_target_db_params() -> dict:
    return {
        "host": os.environ.get("TEST_MYSQL_HOST", "127.0.0.1"),
        "port": int(os.environ.get("TEST_MYSQL_PORT", "3306")),
        "database": os.environ.get("TEST_MYSQL_NAME", "inquire_mysql_test"),
        "username": os.environ.get("TEST_MYSQL_USER", "inquire_test"),
        "password": os.environ.get("TEST_MYSQL_PASSWORD", "Inquire_Test1"),
    }


@pytest.fixture(scope="session")
def mysql_engine(mysql_target_db_params):
    """
    A connected engine for the scratch MySQL database, or skip.

    Provisioning the database and user is on the operator, exactly as it is
    for PostgreSQL -- see the README. The skip message carries the command.
    """
    from sqlalchemy import create_engine, text

    url = _mysql_url(mysql_target_db_params["database"])
    try:
        engine = create_engine(url, pool_pre_ping=True)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - any failure means "not available"
        pytest.skip(
            f"No MySQL at {mysql_target_db_params['host']}:{mysql_target_db_params['port']} "
            f"({exc.__class__.__name__}). MySQL's declared capabilities are UNVERIFIED in this "
            "run. To provision (the password satisfies MySQL 8+'s default "
            "validate_password policy -- mixed case, a digit and a symbol):\n"
            "  CREATE DATABASE IF NOT EXISTS inquire_mysql_test;\n"
            "  CREATE USER IF NOT EXISTS 'inquire_test'@'localhost' "
            "IDENTIFIED BY 'Inquire_Test1';\n"
            "  GRANT ALL PRIVILEGES ON inquire_mysql_test.* TO 'inquire_test'@'localhost';"
        )

    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def mysql_schema(mysql_engine):
    """
    Mirrors the PostgreSQL scratch schema, plus one MyISAM table.

    The MyISAM table exists to prove a negative: that it does not roll back,
    which is the entire reason MySQL declares transactional_preview=False.
    Without it, that capability would look like unearned caution rather than
    a measured fact.
    """
    from sqlalchemy import text

    with mysql_engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS orders"))
        conn.execute(text("DROP TABLE IF EXISTS customers"))
        conn.execute(text("DROP TABLE IF EXISTS legacy_log"))
        conn.execute(
            text(
                """
                CREATE TABLE customers (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    email VARCHAR(255) NOT NULL UNIQUE,
                    name VARCHAR(255)
                ) ENGINE=InnoDB
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE orders (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    customer_id INT,
                    total DECIMAL(10, 2) NOT NULL,
                    FOREIGN KEY (customer_id) REFERENCES customers(id)
                ) ENGINE=InnoDB
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE legacy_log (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    note VARCHAR(255)
                ) ENGINE=MyISAM
                """
            )
        )
    yield mysql_engine


# -- fake OpenAI-compatible LLM server -----------------------------------------
#
# A real local HTTP server (not a mock) speaking the OpenAI chat-completions
# schema, so OpenAICompatibleProvider and the full /ai/chat pipeline are
# exercised through a genuine HTTP round trip -- consistent with this
# project's "no mocks" testing approach elsewhere (real Postgres, real
# migrations, real connectors).


class _FakeLLMState:
    response_content = json.dumps({"sql": "SELECT 1;", "explanation": "default canned response"})
    status_code = 200
    model_name = "fake-model-v1"
    last_request_body: dict | None = None
    request_count = 0

    # Consumed one per request, before response_content is consulted. Needed
    # by anything that makes the pipeline call the LLM more than once in a
    # single request and wants a different answer each time -- the
    # self-correction round-trip, where the first answer must fail and the
    # second must work. Every request body is kept in request_bodies so a
    # test can assert what the second prompt actually contained.
    response_queue: list[str] = []
    request_bodies: list[dict] = []

    # Consumed one per request, before status_code is consulted. Lets a test
    # make the server fail transiently and then recover -- which is the only
    # way to check the provider's retry actually retries, as opposed to
    # checking that a mock was called twice.
    status_queue: list[int] = []
    #: Sent as Retry-After on any non-2xx response when set.
    retry_after: str | None = None

    @classmethod
    def reset(cls) -> None:
        cls.response_content = json.dumps({"sql": "SELECT 1;", "explanation": "default canned response"})
        cls.status_code = 200
        cls.model_name = "fake-model-v1"
        cls.last_request_body = None
        cls.request_count = 0
        cls.response_queue = []
        cls.request_bodies = []
        cls.status_queue = []
        cls.retry_after = None


class _FakeLLMHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", 0))
        body_in = json.loads(self.rfile.read(length))
        _FakeLLMState.last_request_body = body_in
        _FakeLLMState.request_bodies.append(body_in)
        _FakeLLMState.request_count += 1

        if _FakeLLMState.response_queue:
            content = _FakeLLMState.response_queue.pop(0)
        else:
            content = _FakeLLMState.response_content

        if _FakeLLMState.status_queue:
            status = _FakeLLMState.status_queue.pop(0)
        else:
            status = _FakeLLMState.status_code

        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        if status >= 400 and _FakeLLMState.retry_after is not None:
            self.send_header("Retry-After", _FakeLLMState.retry_after)
        self.end_headers()

        body = {
            "model": _FakeLLMState.model_name,
            "choices": [{"message": {"content": content}}],
        }
        self.wfile.write(json.dumps(body).encode())

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass  # silence default request logging to stderr


@pytest.fixture()
def fake_llm_server():
    _FakeLLMState.reset()
    server = HTTPServer(("127.0.0.1", 0), _FakeLLMHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    yield {
        "base_url": f"http://127.0.0.1:{server.server_port}/v1",
        "state": _FakeLLMState,
    }

    server.shutdown()
    thread.join()
