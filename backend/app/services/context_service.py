from uuid import UUID

from app.ai.context.conversation_context import ConversationContext, build_conversation_context
from app.ai.context.schema_context import SchemaContext, build_schema_context
from app.models.database_connection import DatabaseConnection
from app.repositories.message_repository import MessageRepository
from app.repositories.schema_snapshot_repository import SchemaSnapshotRepository
from app.services.exceptions import SchemaSnapshotNotFoundError


class ContextService:
    """Collects schema + conversation history into the structured context
    the Prompt Builder consumes. No LLM calls, no persistence writes."""

    def __init__(
        self,
        snapshot_repository: SchemaSnapshotRepository,
        message_repository: MessageRepository,
    ) -> None:
        self.snapshot_repository = snapshot_repository
        self.message_repository = message_repository

    def build_schema_context(self, connection: DatabaseConnection) -> SchemaContext:
        snapshot = self.snapshot_repository.get_latest(connection.id)
        if snapshot is None:
            raise SchemaSnapshotNotFoundError(
                f"Connection '{connection.id}' has no schema snapshot yet -- refresh it first"
            )
        return build_schema_context(snapshot, connection.dialect)

    def build_conversation_context(self, conversation_id: UUID) -> ConversationContext:
        messages = self.message_repository.list_by_conversation(conversation_id)
        return build_conversation_context(messages)
