from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.execution import ExecutionResponse, WritePreview


class ChatRequest(BaseModel):
    connection_id: UUID
    # max_length bounds LLM token cost per request -- a natural-language
    # question has no legitimate reason to be longer than a few paragraphs.
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: UUID | None = None


class ChatResponse(BaseModel):
    conversation_id: UUID
    message_id: UUID
    sql: str
    explanation: str
    provider: str
    status: Literal["executed", "confirmation_required", "no_query"]
    statement_type: str | None = None
    execution: ExecutionResponse | None = None
    preview: WritePreview | None = Field(
        default=None,
        description=(
            "Set when status is 'confirmation_required'. What the statement would "
            "change, measured by running it in a transaction and rolling it back. "
            "`preview.summary` is a plain-English line safe to show as-is."
        ),
    )
