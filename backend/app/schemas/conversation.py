from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.schemas.message import MessageRead


class ConversationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    connection_id: UUID
    title: str | None
    created_at: datetime
    updated_at: datetime


class ConversationDetailRead(ConversationRead):
    messages: list[MessageRead]
