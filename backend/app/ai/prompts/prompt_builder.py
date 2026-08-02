"""
Consumes the Context Builder's output and produces one prompt (system +
user text) ready to hand to any BaseLLMProvider.
"""

from dataclasses import dataclass

from app.ai.context.conversation_context import ConversationContext
from app.ai.context.schema_context import SchemaContext
from app.ai.context.serializer import serialize_conversation_context, serialize_schema_context
from app.ai.prompts.system_prompt import build_system_prompt
from app.ai.prompts.templates import render_few_shot_examples


@dataclass
class BuiltPrompt:
    system: str
    user: str


def build_prompt(
    *,
    schema_context: SchemaContext,
    conversation_context: ConversationContext,
    question: str,
) -> BuiltPrompt:
    system = build_system_prompt(dialect=schema_context.dialect)

    sections = [render_few_shot_examples(), serialize_schema_context(schema_context)]

    conversation_text = serialize_conversation_context(conversation_context)
    if conversation_text:
        sections.append(conversation_text)

    sections.append(f"User question:\n{question}")

    user = "\n\n".join(sections)
    return BuiltPrompt(system=system, user=user)
