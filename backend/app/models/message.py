import enum
from uuid import UUID

from sqlalchemy import Enum, ForeignKey, Text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models import ORMBase
from app.models.conversation import Conversation


class MessageRole(str, enum.Enum):
    USER = "user"
    ASSISTANT = "assistant"


class Message(ORMBase):
    """
    One turn in a Conversation. `generated_sql` is only ever populated on
    assistant turns that successfully produced a query -- it stays null for
    user turns, and for assistant turns where the LLM couldn't produce SQL
    from the given schema (still a valid outcome, not an error).
    """

    __tablename__ = "messages"

    conversation_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    role: Mapped[MessageRole] = mapped_column(
        Enum(
            MessageRole,
            name="message_role",
            native_enum=True,
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
    )

    content: Mapped[str] = mapped_column(Text, nullable=False)
    """
    The turn as the conversation shows it.

    On an assistant turn this is the reader-facing answer -- what was fetched,
    in the words of the question -- not a description of the SQL. Those are
    two different sentences for two different readers; see sql_explanation.
    """

    generated_sql: Mapped[str | None] = mapped_column(Text, nullable=True)

    sql_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    """
    What the generated SQL does, for whoever reviews it before confirming.
    May name tables and joins.

    Stored rather than derived because confirming a write re-renders the SQL
    panel from the persisted message, and the LLM is never called again on
    that path -- so an unstored explanation would simply vanish at the moment
    someone is deciding whether to run the statement.
    """

    conversation: Mapped[Conversation] = relationship(back_populates="messages")
