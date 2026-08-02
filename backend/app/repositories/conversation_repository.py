from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.conversation import Conversation


class ConversationRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, conversation_id: UUID) -> Conversation | None:
        return self.db.get(Conversation, conversation_id)

    def list_all(self, *, owner_id: UUID | None = None) -> list[Conversation]:
        stmt = select(Conversation).order_by(Conversation.created_at.desc())
        if owner_id is not None:
            stmt = stmt.where(Conversation.user_id == owner_id)
        return list(self.db.scalars(stmt))

    def create(self, conversation: Conversation) -> Conversation:
        self.db.add(conversation)
        self.db.commit()
        self.db.refresh(conversation)
        return conversation

    def delete(self, conversation: Conversation) -> None:
        self.db.delete(conversation)
        self.db.commit()
