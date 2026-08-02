"""Builds recent conversation history into prompt-ready context."""

from dataclasses import dataclass, field

from app.models.message import Message

DEFAULT_MAX_MESSAGES = 10


@dataclass
class ConversationTurn:
    role: str
    content: str


@dataclass
class ConversationContext:
    turns: list[ConversationTurn] = field(default_factory=list)


def build_conversation_context(
    messages: list[Message], *, max_messages: int = DEFAULT_MAX_MESSAGES
) -> ConversationContext:
    recent = messages[-max_messages:] if max_messages > 0 else messages
    return ConversationContext(
        turns=[ConversationTurn(role=message.role.value, content=message.content) for message in recent]
    )
