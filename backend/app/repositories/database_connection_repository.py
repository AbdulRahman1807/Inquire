from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.database_connection import ConnectionStatus, DatabaseConnection


class DatabaseConnectionRepository:
    """Data access for DatabaseConnection. No business logic here."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, connection_id: UUID) -> DatabaseConnection | None:
        return self.db.get(DatabaseConnection, connection_id)

    def get_by_name(self, name: str) -> DatabaseConnection | None:
        stmt = select(DatabaseConnection).where(DatabaseConnection.name == name)
        return self.db.scalar(stmt)

    def list_all(self, *, owner_id: UUID | None = None) -> list[DatabaseConnection]:
        stmt = select(DatabaseConnection).order_by(DatabaseConnection.created_at)
        if owner_id is not None:
            stmt = stmt.where(DatabaseConnection.owner_id == owner_id)
        return list(self.db.scalars(stmt))

    def create(self, connection: DatabaseConnection) -> DatabaseConnection:
        self.db.add(connection)
        self.db.commit()
        self.db.refresh(connection)
        return connection

    def save(self, connection: DatabaseConnection) -> DatabaseConnection:
        self.db.commit()
        self.db.refresh(connection)
        return connection

    def delete(self, connection: DatabaseConnection) -> None:
        self.db.delete(connection)
        self.db.commit()

    def update_test_result(
        self,
        connection: DatabaseConnection,
        *,
        status: ConnectionStatus,
        last_error: str | None,
        tested_at: datetime,
    ) -> DatabaseConnection:
        connection.status = status
        connection.last_error = last_error
        connection.last_tested_at = tested_at
        return self.save(connection)

    def update_sync_time(self, connection: DatabaseConnection, *, synced_at: datetime) -> DatabaseConnection:
        connection.last_synced_at = synced_at
        return self.save(connection)
