from uuid import UUID

from app.ai.context.conversation_context import ConversationContext, build_conversation_context
from app.ai.context.schema_context import SchemaContext, build_schema_context
from app.ai.context.table_selection import select_tables
from app.models.database_connection import DatabaseConnection
from app.models.user import User
from app.repositories.message_repository import MessageRepository
from app.repositories.schema_note_repository import SchemaNoteRepository
from app.repositories.schema_snapshot_repository import SchemaSnapshotRepository
from app.services.exceptions import SchemaSnapshotNotFoundError
from app.services.starter_questions import build_starter_questions
from app.services.table_access_service import TableAccessService


class ContextService:
    """Collects schema + conversation history into the structured context
    the Prompt Builder consumes. No LLM calls, no persistence writes."""

    def __init__(
        self,
        snapshot_repository: SchemaSnapshotRepository,
        message_repository: MessageRepository,
        table_access_service: TableAccessService,
        note_repository: SchemaNoteRepository,
    ) -> None:
        self.snapshot_repository = snapshot_repository
        self.message_repository = message_repository
        self.table_access_service = table_access_service
        self.note_repository = note_repository

    def build_schema_context(
        self, connection: DatabaseConnection, user: User, *, question: str, earlier: str = ""
    ) -> SchemaContext:
        """
        The schema as *user* may see it. This keeps the model from suggesting
        or using other tables; it is not the permission check, which runs on
        the SQL itself. On a large database, only the tables that best fit
        *question* are described; see select_tables.
        """
        snapshot = self.snapshot_repository.get_latest(connection.id)
        if snapshot is None:
            raise SchemaSnapshotNotFoundError(
                f"Connection '{connection.id}' has no schema snapshot yet -- refresh it first"
            )
        context = build_schema_context(
            snapshot,
            connection.dialect,
            allowed=self.table_access_service.allowed_tables(user, connection.id),
            notes=self.note_repository.list_for_connection(connection.id),
        )
        return select_tables(context, question, earlier=earlier)

    def starter_questions(self, connection: DatabaseConnection, user: User) -> list[str]:
        snapshot = self.snapshot_repository.get_latest(connection.id)
        if snapshot is None:
            return []
        allowed = self.table_access_service.allowed_tables(user, connection.id)
        return build_starter_questions(
            [
                table
                for schema in snapshot.schemas
                for table in schema.tables
                if allowed is None or (schema.name, table.name) in allowed
            ]
        )

    def build_conversation_context(self, conversation_id: UUID) -> ConversationContext:
        messages = self.message_repository.list_by_conversation(conversation_id)
        return build_conversation_context(messages)
