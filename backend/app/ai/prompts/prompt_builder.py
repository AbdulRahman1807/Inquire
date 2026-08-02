"""
Consumes the Context Builder's output and produces one prompt (system +
user text) ready to hand to any BaseLLMProvider.
"""

from dataclasses import dataclass

from app.ai.context.conversation_context import ConversationContext
from app.ai.context.schema_context import SchemaContext
from app.ai.context.serializer import serialize_conversation_context, serialize_schema_context
from app.ai.prompts.system_prompt import build_system_prompt
from app.ai.prompts.templates import REPAIR_INSTRUCTIONS, render_few_shot_examples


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

    sections = [
        render_few_shot_examples(schema_context.dialect),
        serialize_schema_context(schema_context),
    ]

    conversation_text = serialize_conversation_context(conversation_context)
    if conversation_text:
        sections.append(conversation_text)

    sections.append(f"User question:\n{question}")

    user = "\n\n".join(sections)
    return BuiltPrompt(system=system, user=user)


def build_repair_prompt(
    *,
    schema_context: SchemaContext,
    question: str,
    failed_sql: str,
    db_error: str,
) -> BuiltPrompt:
    """
    A second, corrective prompt for SQL the database has already rejected.

    Same system prompt as generation -- the output contract, the dialect and
    the "only use tables you were given" rule all still apply, and restating
    them differently here would be a second place for them to drift.

    What's dropped: the few-shot examples and the conversation history. The
    model isn't being asked what the user meant a second time; that was
    settled on the first pass and is fixed here as `question`. It is being
    asked to reconcile one statement with one error, and the schema is the
    only context that helps with that. Dropping them also keeps the retry's
    token cost well under the original call's.
    """
    system = build_system_prompt(dialect=schema_context.dialect)

    sections = [
        serialize_schema_context(schema_context),
        f"Original question:\n{question}",
        f"The SQL you generated:\n{failed_sql}",
        f"The error the database returned:\n{db_error}",
        REPAIR_INSTRUCTIONS,
    ]

    return BuiltPrompt(system=system, user="\n\n".join(sections))
