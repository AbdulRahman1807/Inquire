"""Renders the structured context objects into plain text for the prompt."""

from app.ai.context.conversation_context import ConversationContext
from app.ai.context.schema_context import SchemaContext, TableContext


_LIMITED_NOTE = (
    "Some tables are left out because the person asking may not use them. If they ask for "
    "something this database might hold but the tables here don't, say they may not have "
    'access to it and can ask an administrator, and return an empty string for "sql".'
)


_NOTES_NOTE = (
    "The notes were written by this database's administrator. Go by them, not by what a name "
    "suggests."
)

_NOT_SHOWN_NOTE = (
    "This database has more tables than fit here. These are the others, by name only, grouped by "
    "schema. Never guess their columns. If the question needs one of them, name it in your reply "
    "and ask the person to confirm it is the right one, and return an empty string for \"sql\"."
)

#: Room for a few hundred names. Past that the list costs more than it helps.
_MAX_NAMES_LENGTH = 6_000


def _serialize_names(tables: list[tuple[str, str]]) -> list[str]:
    by_schema: dict[str, list[str]] = {}
    room = _MAX_NAMES_LENGTH
    for shown, (schema, name) in enumerate(tables):
        room -= len(name) + 2
        if room < 0:
            break
        by_schema.setdefault(schema, []).append(name)
    else:
        shown = len(tables)

    lines = [f"- {schema}: {', '.join(names)}" for schema, names in by_schema.items()]
    if shown < len(tables):
        lines.append(f"- and {len(tables) - shown} more")
    return lines


def serialize_table(table: TableContext) -> str:
    lines = [f"- {table.schema_name}.{table.name} ({', '.join(table.columns)})"]
    if table.is_view:
        lines.append("  a view: read from it, never change it")
    for column, note in sorted(table.notes.items()):
        lines.append(f"  note on {column}: {note}" if column else f"  note: {note}")
    if table.primary_key:
        lines.append(f"  primary key: {', '.join(table.primary_key)}")
    for fk in table.foreign_keys:
        lines.append(f"  foreign key: {fk}")
    return "\n".join(lines)


def serialize_schema_context(context: SchemaContext) -> str:
    if not context.tables and context.limited:
        return f"Database dialect: {context.dialect}\n\n(No tables.)\n\n{_LIMITED_NOTE}"

    if not context.tables:
        return f"Database dialect: {context.dialect}\n\n(No tables discovered yet.)"

    lines = [f"Database dialect: {context.dialect}", "", "Tables:"]

    lines += [serialize_table(table) for table in context.tables]

    if any(table.notes for table in context.tables):
        lines += ["", _NOTES_NOTE]

    if context.terms:
        lines += ["", "What these words mean to the people asking:"]
        lines += [f"- {term}: {meaning}" for term, meaning in context.terms.items()]

    if context.not_shown:
        lines += ["", _NOT_SHOWN_NOTE, *_serialize_names(context.not_shown)]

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
