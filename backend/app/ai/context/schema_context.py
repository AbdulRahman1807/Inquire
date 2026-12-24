"""
Builds a compact, prompt-ready structural representation of a database's
schema from a persisted SchemaSnapshot -- this is the entire reason Phase 3
(Metadata Intelligence Layer) exists: "load the latest snapshot" instead of
"connect and inspect on every request."
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from app.models.database_connection import DatabaseDialect
from app.models.schema_note import SchemaNote
from app.models.schema_snapshot import SchemaSnapshot


@dataclass
class TableContext:
    schema_name: str
    name: str
    columns: list[str]
    primary_key: list[str]
    foreign_keys: list[str]
    #: The (schema, table) pairs its foreign keys point to.
    linked: list[tuple[str, str]] = field(default_factory=list)
    is_view: bool = False
    #: What an administrator wrote, by column name; "" is the table itself.
    notes: dict[str, str] = field(default_factory=dict)


@dataclass
class SchemaContext:
    dialect: str
    tables: list[TableContext] = field(default_factory=list)
    #: True when tables were left out because the person asking may not use them.
    limited: bool = False
    #: (schema, table) of those that did not fit, best match first. The model
    #: gets only the names.
    not_shown: list[tuple[str, str]] = field(default_factory=list)
    #: Business terms and what they mean here.
    terms: dict[str, str] = field(default_factory=dict)


def build_schema_context(
    snapshot: SchemaSnapshot,
    dialect: DatabaseDialect,
    *,
    allowed: set[tuple[str, str]] | None = None,
    notes: Sequence[SchemaNote] = (),
) -> SchemaContext:
    """*allowed* is the (schema, table) pairs to include; None includes every table."""
    tables = []
    limited = False
    terms = {n.term: n.note for n in notes if n.term}
    table_notes: dict[tuple[str, str], dict[str, str]] = {}
    for n in notes:
        if not n.term:
            table_notes.setdefault((n.schema_name, n.table_name), {})[n.column_name] = n.note

    for db_schema in snapshot.schemas:
        views = {view.name for view in db_schema.views}
        for table in db_schema.tables:
            if allowed is not None and (db_schema.name, table.name) not in allowed:
                limited = True
                continue
            columns = [
                f"{col.name} {col.type}{'' if col.nullable else ' NOT NULL'}" for col in table.columns
            ]
            primary_key = [col.name for col in table.columns if col.is_primary_key]
            visible_keys = [
                fk
                for fk in table.foreign_keys
                # A key to a table that was left out would name it.
                if allowed is None
                or (fk.referred_schema or db_schema.name, fk.referred_table) in allowed
            ]
            foreign_keys = [
                f"({', '.join(fk.constrained_columns)}) -> "
                f"{fk.referred_table}({', '.join(fk.referred_columns)})"
                for fk in visible_keys
            ]

            tables.append(
                TableContext(
                    schema_name=db_schema.name,
                    name=table.name,
                    columns=columns,
                    primary_key=primary_key,
                    foreign_keys=foreign_keys,
                    linked=[
                        (fk.referred_schema or db_schema.name, fk.referred_table)
                        for fk in visible_keys
                    ],
                    is_view=table.name in views,
                    notes=table_notes.get((db_schema.name, table.name), {}),
                )
            )

    return SchemaContext(dialect=dialect.value, tables=tables, limited=limited, terms=terms)
