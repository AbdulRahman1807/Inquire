from uuid import UUID

from app.models.conversation import Conversation
from app.models.message import Message, MessageRole
from app.models.user import User
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.message_repository import MessageRepository
from app.services.conversation_access import authorize_conversation_access
from app.services.exceptions import ConversationNotFoundError


class ConversationService:
    """Owns Conversation/Message persistence and access control. No LLM calls here."""

    def __init__(
        self, conversation_repository: ConversationRepository, message_repository: MessageRepository
    ) -> None:
        self.conversation_repository = conversation_repository
        self.message_repository = message_repository

    def list_conversations(self, *, current_user: User) -> list[Conversation]:
        owner_id = None if current_user.is_superuser else current_user.id
        return self.conversation_repository.list_all(owner_id=owner_id)

    def get_conversation(self, conversation_id: UUID, *, current_user: User) -> Conversation:
        conversation = self._get(conversation_id)
        authorize_conversation_access(conversation, current_user)
        return conversation

    def delete_conversation(self, conversation_id: UUID, *, current_user: User) -> None:
        conversation = self._get(conversation_id)
        authorize_conversation_access(conversation, current_user)
        self.conversation_repository.delete(conversation)

    def start_conversation(self, *, connection_id: UUID, owner: User) -> Conversation:
        conversation = Conversation(user_id=owner.id, connection_id=connection_id)
        return self.conversation_repository.create(conversation)

    def add_user_message(self, conversation: Conversation, *, content: str) -> Message:
        message = Message(conversation_id=conversation.id, role=MessageRole.USER, content=content)
        return self.message_repository.create(message)

    def add_assistant_message(
        self,
        conversation: Conversation,
        *,
        content: str,
        generated_sql: str | None,
        sql_explanation: str | None = None,
    ) -> Message:
        message = Message(
            conversation_id=conversation.id,
            role=MessageRole.ASSISTANT,
            content=content,
            generated_sql=generated_sql or None,
            sql_explanation=sql_explanation or None,
        )
        return self.message_repository.create(message)

    def _get(self, conversation_id: UUID) -> Conversation:
        conversation = self.conversation_repository.get_by_id(conversation_id)
        if conversation is None:
            raise ConversationNotFoundError(f"Conversation '{conversation_id}' not found")
        return conversation
