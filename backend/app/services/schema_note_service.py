from uuid import UUID

from app.models.user import User
from app.repositories.schema_note_repository import SchemaNoteRepository
from app.schemas.schema_note import SchemaNoteData, SchemaNotesRead
from app.services.connection_access import authorize_connection_access
from app.services.database_connection_service import DatabaseConnectionService
from app.services.exceptions import DatabaseConnectionAccessDeniedError, TableNotFoundError
from app.services.metadata_service import MetadataService
from app.services.table_access_service import TableAccessService


class SchemaNoteService:
    """
    Reads and saves the notes on a connection. Only its owner or a superuser
    may change them, the same rule as for the connection itself.
    """

    def __init__(
        self,
        repository: SchemaNoteRepository,
        connection_service: DatabaseConnectionService,
        metadata_service: MetadataService,
        table_access_service: TableAccessService,
    ) -> None:
        self.repository = repository
        self.connection_service = connection_service
        self.metadata_service = metadata_service
        self.table_access_service = table_access_service

    def list_notes(self, connection_id: UUID, *, current_user: User) -> SchemaNotesRead:
        connection = self.connection_service.get_connection(connection_id, current_user=current_user)
        notes = self.repository.list_for_connection(connection_id)
        try:
            authorize_connection_access(connection, current_user)
            can_edit = True
        except DatabaseConnectionAccessDeniedError:
            can_edit = False
            allowed = self.table_access_service.allowed_tables(current_user, connection_id)
            notes = [
                n
                for n in notes
                if n.term or allowed is None or (n.schema_name, n.table_name) in allowed
            ]
        return SchemaNotesRead(
            can_edit=can_edit, notes=[SchemaNoteData.model_validate(n) for n in notes]
        )

    def save_note(self, connection_id: UUID, data: SchemaNoteData, *, current_user: User) -> None:
        connection = self.connection_service.get_connection(connection_id, current_user=current_user)
        authorize_connection_access(connection, current_user)

        subject = data.model_dump(exclude={"note"})
        if not data.note:
            # Without looking for the table, so a dropped one's note can go too.
            self.repository.delete(connection_id, **subject)
            return
        if data.table_name:
            self._require_known(connection_id, data, current_user)
        self.repository.save(connection_id, note=data.note, **subject)

    def _require_known(self, connection_id: UUID, data: SchemaNoteData, current_user: User) -> None:
        for table in self.metadata_service.get_tables(connection_id, current_user=current_user):
            if (table.schema_name, table.name) == (data.schema_name, data.table_name):
                if not data.column_name or data.column_name in {c.name for c in table.columns}:
                    return
        name = ".".join(filter(None, [data.schema_name, data.table_name, data.column_name]))
        raise TableNotFoundError(f"Unknown table or column: {name}")
