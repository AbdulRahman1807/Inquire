from datetime import datetime, timezone
from uuid import UUID

from app.connectors.base import BaseConnector, ConnectionParams, ConnectionTestResult, DatabaseMetadata
from app.connectors.registry import get_connector
from app.core.encryption import decrypt, encrypt
from app.models.database_connection import ConnectionStatus, DatabaseConnection
from app.models.user import User
from app.repositories.database_connection_repository import DatabaseConnectionRepository
from app.schemas.database_connection import DatabaseConnectionCreate, DatabaseConnectionUpdate
from app.services.connection_access import authorize_connection_access
from sqlalchemy.exc import SQLAlchemyError

from app.services.exceptions import (
    DatabaseConnectionAlreadyExistsError,
    DatabaseConnectionNotFoundError,
    DatabaseUnreachableError,
    UnsupportedDialectError,
)

_MUTABLE_FIELDS = ("host", "port", "database", "username", "ssl_mode")


class DatabaseConnectionService:
    """
    Business rules for managing shared, admin-provisioned database
    connections -- these are platform infrastructure (like an LLMProvider),
    not a personal resource: an admin sets one up once, and any user with
    connections:read/ai:chat then queries through it via chat or the schema
    explorer. Ownership only matters for *mutating* a connection.

    Access is gated on two independent axes: RBAC permissions
    (connections:read/write/test, checked at the router) decide whether a
    user can use these endpoints at all; authorize_connection_access
    additionally restricts *editing or deleting* a connection to its owner
    or a superuser. Read paths (list/get, and schema/tables/relationships in
    MetadataService) are intentionally NOT ownership-gated -- any user who
    can read connections at all can see and query all of them, since that's
    how a shared connection actually gets used.
    """

    def __init__(self, repository: DatabaseConnectionRepository) -> None:
        self.repository = repository

    def create_connection(self, data: DatabaseConnectionCreate, *, owner: User) -> DatabaseConnection:
        if self.repository.get_by_name(data.name) is not None:
            raise DatabaseConnectionAlreadyExistsError(f"Connection '{data.name}' already exists")

        connection = DatabaseConnection(
            name=data.name,
            dialect=data.dialect,
            host=data.host,
            port=data.port,
            database=data.database,
            username=data.username,
            encrypted_password=encrypt(data.password),
            ssl_mode=data.ssl_mode,
            owner_id=owner.id,
        )
        return self.repository.create(connection)

    def list_connections(self, *, current_user: User) -> list[DatabaseConnection]:
        # Shared infrastructure, not per-user -- everyone with connections:read
        # sees every connection, same as an admin/superuser always has.
        return self.repository.list_all(owner_id=None)

    def get_connection(self, connection_id: UUID, *, current_user: User) -> DatabaseConnection:
        # No ownership check here (see class docstring) -- reading a
        # connection (used by the chat pipeline for every message) is a
        # shared-read path, not restricted to whoever created it.
        return self._get(connection_id)

    def update_connection(
        self,
        connection_id: UUID,
        data: DatabaseConnectionUpdate,
        *,
        current_user: User,
    ) -> DatabaseConnection:
        connection = self._get(connection_id)
        authorize_connection_access(connection, current_user)

        if data.name is not None and data.name != connection.name:
            if self.repository.get_by_name(data.name) is not None:
                raise DatabaseConnectionAlreadyExistsError(f"Connection '{data.name}' already exists")
            connection.name = data.name

        params_changed = False
        for field_name in _MUTABLE_FIELDS:
            value = getattr(data, field_name)
            if value is not None:
                setattr(connection, field_name, value)
                params_changed = True

        if data.password is not None:
            connection.encrypted_password = encrypt(data.password)
            params_changed = True

        # Connection parameters changed underneath a previously-tested
        # connection: its last test result no longer means anything.
        if params_changed:
            connection.status = ConnectionStatus.UNTESTED
            connection.last_error = None

        return self.repository.save(connection)

    def delete_connection(self, connection_id: UUID, *, current_user: User) -> None:
        connection = self._get(connection_id)
        authorize_connection_access(connection, current_user)
        self.repository.delete(connection)

    def test_connection(self, connection_id: UUID, *, current_user: User) -> ConnectionTestResult:
        connection = self._get(connection_id)
        authorize_connection_access(connection, current_user)

        connector = self._build_connector(connection)
        result = self._run_connector(connector.test_connection, connection)

        self.repository.update_test_result(
            connection,
            status=ConnectionStatus.CONNECTED if result.success else ConnectionStatus.FAILED,
            last_error=None if result.success else result.message,
            tested_at=datetime.now(timezone.utc),
        )

        return result

    def discover_schema(self, connection_id: UUID, *, current_user: User) -> DatabaseMetadata:
        connection = self._get(connection_id)
        authorize_connection_access(connection, current_user)

        connector = self._build_connector(connection)
        metadata = self._run_connector(connector.discover_schema, connection)

        self.repository.update_sync_time(connection, synced_at=datetime.now(timezone.utc))

        return metadata

    # -- internal ------------------------------------------------------------

    def _build_connector(self, connection: DatabaseConnection) -> BaseConnector:
        params = ConnectionParams(
            host=connection.host,
            port=connection.port,
            database=connection.database,
            username=connection.username,
            password=decrypt(connection.encrypted_password),
            ssl_mode=connection.ssl_mode,
        )
        # get_connector raises UnsupportedDialectError itself -- the same
        # class this module imports -- so it needs no translation here.
        return get_connector(connection.dialect, params)

    @staticmethod
    def _run_connector(fn, connection: DatabaseConnection):
        """
        Run a connector method, translating the two ways it can fail through
        no fault of the caller's into clean domain errors rather than a 500.

        A missing DBAPI driver (`pymysql` absent for a MySQL connection)
        becomes the same UnsupportedDialectError as an unregistered dialect.

        An unreachable server becomes DatabaseUnreachableError. That path
        went unhandled for a long time because the only dialect anyone
        tested it with was one whose connector did not exist, so it failed
        earlier with a different error -- meaning `POST /refresh` against
        *any* database that happened to be down returned a 500 blaming this
        service for the target's outage.
        """
        try:
            return fn()
        except (ImportError, ModuleNotFoundError) as exc:
            raise UnsupportedDialectError(
                f"Driver not installed for dialect '{connection.dialect.value}': {exc}"
            ) from exc
        except SQLAlchemyError as exc:
            # str(exc) on a connection failure carries the DSN, and the DSN
            # carries the password. Only the underlying driver's own message
            # is surfaced, never the SQLAlchemy wrapper's.
            reason = str(getattr(exc, "orig", None) or exc.__class__.__name__)
            raise DatabaseUnreachableError(
                f"Could not reach '{connection.name}' at "
                f"{connection.host}:{connection.port} — {reason}"
            ) from exc

    def _get(self, connection_id: UUID) -> DatabaseConnection:
        connection = self.repository.get_by_id(connection_id)
        if connection is None:
            raise DatabaseConnectionNotFoundError(f"Database connection '{connection_id}' not found")
        return connection
