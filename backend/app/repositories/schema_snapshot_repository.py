from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.schema_snapshot import SchemaSnapshot


class SchemaSnapshotRepository:
    """
    Data access for SchemaSnapshot. Snapshots are append-only: there is no
    update/delete here, only create and read -- "latest" is derived by
    `version`, not tracked as mutable state.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_latest(self, connection_id: UUID) -> SchemaSnapshot | None:
        stmt = (
            select(SchemaSnapshot)
            .where(SchemaSnapshot.connection_id == connection_id)
            .order_by(SchemaSnapshot.version.desc())
            .limit(1)
        )
        return self.db.scalar(stmt)

    def get_latest_version_number(self, connection_id: UUID) -> int:
        stmt = select(func.max(SchemaSnapshot.version)).where(
            SchemaSnapshot.connection_id == connection_id
        )
        return self.db.scalar(stmt) or 0

    def create(self, snapshot: SchemaSnapshot) -> SchemaSnapshot:
        self.db.add(snapshot)
        self.db.commit()
        self.db.refresh(snapshot)
        return snapshot
