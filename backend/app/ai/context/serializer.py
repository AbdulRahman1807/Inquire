"""Renders the structured context objects into plain text for the prompt."""

from app.ai.context.conversation_context import ConversationContext
from app.ai.context.schema_context import SchemaContext


def serialize_schema_context(context: SchemaContext) -> str:
    if not context.tables:
        return f"Database dialect: {context.dialect}\n\n(No tables discovered yet.)"

    lines = [f"Database dialect: {context.dialect}", "", "Tables:"]

    for table in context.tables:
        lines.append(f"- {table.schema_name}.{table.name} ({', '.join(table.columns)})")
        if table.primary_key:
            lines.append(f"  primary key: {', '.join(table.primary_key)}")
        for fk in table.foreign_keys:
            lines.append(f"  foreign key: {fk}")

    return "\n".join(lines)


def serialize_conversation_context(context: ConversationContext) -> str:
    if not context.turns:
        return ""

    lines = ["Conversation so far:"]
    for turn in context.turns:
        lines.append(f"{turn.role}: {turn.content}")

    return "\n".join(lines)
