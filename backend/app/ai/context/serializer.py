"""Renders the structured context objects into plain text for the prompt."""

from app.ai.context.conversation_context import ConversationContext
from app.ai.context.schema_context import SchemaContext


_LIMITED_NOTE = (
    "Some tables are left out because the person asking may not use them. If they ask for "
    "something this database might hold but the tables here don't, say they may not have "
    'access to it and can ask an administrator, and return an empty string for "sql".'
)


def serialize_schema_context(context: SchemaContext) -> str:
    if not context.tables and context.limited:
        return f"Database dialect: {context.dialect}\n\n(No tables.)\n\n{_LIMITED_NOTE}"

    if not context.tables:
        return f"Database dialect: {context.dialect}\n\n(No tables discovered yet.)"

    lines = [f"Database dialect: {context.dialect}", "", "Tables:"]

    for table in context.tables:
        lines.append(f"- {table.schema_name}.{table.name} ({', '.join(table.columns)})")
        if table.primary_key:
            lines.append(f"  primary key: {', '.join(table.primary_key)}")
        for fk in table.foreign_keys:
            lines.append(f"  foreign key: {fk}")

    if context.limited:
        lines += ["", _LIMITED_NOTE]

    return "\n".join(lines)


def serialize_conversation_context(context: ConversationContext) -> str:
    if not context.turns:
        return ""

    lines = ["Conversation so far:"]
    for turn in context.turns:
        lines.append(f"{turn.role}: {turn.content}")

    return "\n".join(lines)
