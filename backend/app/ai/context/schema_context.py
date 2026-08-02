"""
Builds a compact, prompt-ready structural representation of a database's
schema from a persisted SchemaSnapshot -- this is the entire reason Phase 3
(Metadata Intelligence Layer) exists: "load the latest snapshot" instead of
"connect and inspect on every request."
"""

from dataclasses import dataclass, field

from app.models.database_connection import DatabaseDialect
from app.models.schema_snapshot import SchemaSnapshot


@dataclass
class TableContext:
    schema_name: str
    name: str
    columns: list[str]
    primary_key: list[str]
    foreign_keys: list[str]


@dataclass
class SchemaContext:
    dialect: str
    tables: list[TableContext] = field(default_factory=list)


def build_schema_context(snapshot: SchemaSnapshot, dialect: DatabaseDialect) -> SchemaContext:
    tables = []

    for db_schema in snapshot.schemas:
        for table in db_schema.tables:
            columns = [
                f"{col.name} {col.type}{'' if col.nullable else ' NOT NULL'}" for col in table.columns
            ]
            primary_key = [col.name for col in table.columns if col.is_primary_key]
            foreign_keys = [
                f"({', '.join(fk.constrained_columns)}) -> "
                f"{fk.referred_table}({', '.join(fk.referred_columns)})"
                for fk in table.foreign_keys
            ]

            tables.append(
                TableContext(
                    schema_name=db_schema.name,
                    name=table.name,
                    columns=columns,
                    primary_key=primary_key,
                    foreign_keys=foreign_keys,
                )
            )

    return SchemaContext(dialect=dialect.value, tables=tables)
