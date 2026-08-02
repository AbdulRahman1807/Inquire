from uuid import UUID

from app.connectors.base import DatabaseMetadata
from app.models.database_connection import DatabaseConnection
from app.models.schema_snapshot import (
    DatabaseColumn,
    DatabaseForeignKey,
    DatabaseIndex,
    DatabaseSchema,
    DatabaseTable,
    DatabaseView,
    SchemaSnapshot,
)
from app.models.user import User
from app.repositories.database_connection_repository import DatabaseConnectionRepository
from app.repositories.schema_snapshot_repository import SchemaSnapshotRepository
from app.services.database_connection_service import DatabaseConnectionService
from app.services.exceptions import DatabaseConnectionNotFoundError, SchemaSnapshotNotFoundError
from app.services.schema_hashing import compute_schema_hash


class MetadataService:
    """
    Turns raw, live schema discovery into a persistent, versioned semantic
    model: "connect and inspect on every request" becomes "load the latest
    snapshot." No LLM, no SQL generation -- purely the structural knowledge
    layer that later phases build prompt context from.
    """

    def __init__(
        self,
        snapshot_repository: SchemaSnapshotRepository,
        connection_repository: DatabaseConnectionRepository,
        database_connection_service: DatabaseConnectionService,
    ) -> None:
        self.snapshot_repository = snapshot_repository
        self.connection_repository = connection_repository
        self.database_connection_service = database_connection_service

    def refresh_snapshot(self, connection_id: UUID, *, current_user: User) -> SchemaSnapshot:
        # Authorizes ownership, hits the live customer database, and updates
        # last_synced_at -- all already handled by discover_schema.
        metadata = self.database_connection_service.discover_schema(connection_id, current_user=current_user)

        latest = self.snapshot_repository.get_latest(connection_id)
        new_hash = compute_schema_hash(metadata)

        if latest is not None and latest.schema_hash == new_hash:
            return latest  # structurally unchanged -- no new version

        next_version = (latest.version if latest is not None else 0) + 1
        snapshot = _build_snapshot(connection_id, next_version, new_hash, metadata)
        return self.snapshot_repository.create(snapshot)

    def get_latest_snapshot(self, connection_id: UUID, *, current_user: User) -> SchemaSnapshot:
        # No ownership check -- reading a connection's schema is a shared-read
        # path (see DatabaseConnectionService's docstring), needed by any
        # connections:read user to browse the schema explorer or chat.
        self._get_connection(connection_id)

        snapshot = self.snapshot_repository.get_latest(connection_id)
        if snapshot is None:
            raise SchemaSnapshotNotFoundError(
                f"Connection '{connection_id}' has no schema snapshot yet -- refresh it first"
            )
        return snapshot

    def get_tables(
        self, connection_id: UUID, *, current_user: User, search: str | None = None
    ) -> list[DatabaseTable]:
        snapshot = self.get_latest_snapshot(connection_id, current_user=current_user)
        tables = [table for db_schema in snapshot.schemas for table in db_schema.tables]

        if search:
            needle = search.lower()
            tables = [
                table
                for table in tables
                if needle in table.name.lower() or any(needle in col.name.lower() for col in table.columns)
            ]

        return tables

    def get_relationships(self, connection_id: UUID, *, current_user: User) -> list[DatabaseForeignKey]:
        snapshot = self.get_latest_snapshot(connection_id, current_user=current_user)
        return [
            fk
            for db_schema in snapshot.schemas
            for table in db_schema.tables
            for fk in table.foreign_keys
        ]

    # -- internal ------------------------------------------------------------

    def _get_connection(self, connection_id: UUID) -> DatabaseConnection:
        connection = self.connection_repository.get_by_id(connection_id)
        if connection is None:
            raise DatabaseConnectionNotFoundError(f"Database connection '{connection_id}' not found")
        return connection


def _build_snapshot(
    connection_id: UUID, version: int, schema_hash: str, metadata: DatabaseMetadata
) -> SchemaSnapshot:
    snapshot = SchemaSnapshot(connection_id=connection_id, version=version, schema_hash=schema_hash)

    for schema in metadata.schemas:
        db_schema = DatabaseSchema(name=schema.name)

        for table in schema.tables:
            pk_columns = set(table.primary_key)
            db_table = DatabaseTable(name=table.name)

            db_table.columns = [
                DatabaseColumn(
                    name=col.name,
                    type=col.type,
                    nullable=col.nullable,
                    default=col.default,
                    is_primary_key=col.name in pk_columns,
                )
                for col in table.columns
            ]
            db_table.foreign_keys = [
                DatabaseForeignKey(
                    constrained_columns=fk.constrained_columns,
                    referred_schema=fk.referred_schema,
                    referred_table=fk.referred_table,
                    referred_columns=fk.referred_columns,
                )
                for fk in table.foreign_keys
            ]
            db_table.indexes = [
                DatabaseIndex(name=idx.name, columns=idx.columns, unique=idx.unique)
                for idx in table.indexes
            ]
            db_schema.tables.append(db_table)

        db_schema.views = [DatabaseView(name=view_name) for view_name in schema.views]
        snapshot.schemas.append(db_schema)

    return snapshot
