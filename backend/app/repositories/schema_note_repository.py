from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.schema_note import SchemaNote


class SchemaNoteRepository:
    """Data access for SchemaNote."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_for_connection(self, connection_id: UUID) -> list[SchemaNote]:
        stmt = (
            select(SchemaNote)
            .where(SchemaNote.connection_id == connection_id)
            .order_by(
                SchemaNote.term,
                SchemaNote.schema_name,
                SchemaNote.table_name,
                SchemaNote.column_name,
            )
        )
        return list(self.db.scalars(stmt))

    def save(self, connection_id: UUID, *, note: str, **subject: str) -> None:
        stmt = insert(SchemaNote).values(connection_id=connection_id, note=note, **subject)
        self.db.execute(
            stmt.on_conflict_do_update(
                constraint="uq_schema_notes_connection_subject",
                set_={"note": note, "updated_at": func.now()},
            )
        )
        self.db.commit()

    def delete(self, connection_id: UUID, **subject: str) -> None:
        self.db.execute(
            delete(SchemaNote).filter_by(connection_id=connection_id, **subject)
        )
        self.db.commit()
