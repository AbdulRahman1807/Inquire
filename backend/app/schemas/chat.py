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
    explanation: str = Field(
        description=(
            "The reply to show the person who asked, in the words of their "
            "question. Never a description of the SQL -- someone using this "
            "product is doing so because they do not read SQL, so narrating the "
            "query at them defeats the point. For the technical description, "
            "see `sql_explanation`."
        ),
    )
    sql_explanation: str = Field(
        default="",
        description=(
            "What the generated SQL does, for whoever reviews it before it "
            "runs. May name tables and joins. Belongs beside the SQL, not at "
            "the top of the answer."
        ),
    )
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
    repair_attempts: int = Field(
        default=0,
        description=(
            "How many corrected attempts it took after the database rejected the "
            "first statement. 0 means the first attempt ran. Non-zero means `sql` "
            "and `message_id` describe the correction, not the original."
        ),
    )
    original_sql: str | None = Field(
        default=None,
        description=(
            "The statement the database rejected, when repair_attempts > 0. "
            "Surfaced rather than hidden: an answer that took two tries is worth "
            "checking before it is acted on."
        ),
    )
