"""
Deterministic hashing of discovered schema metadata, used to detect whether
a re-discovered schema actually changed before creating a new snapshot
version. Pure function, no DB access -- independently unit-testable.
"""

import hashlib
import json

from app.connectors.base import DatabaseMetadata


def compute_schema_hash(metadata: DatabaseMetadata) -> str:
    canonical = _canonicalize(metadata)
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _canonicalize(metadata: DatabaseMetadata) -> dict:
    # Sorted at every level so identical schemas hash identically regardless
    # of the order the DB catalog / Inspector happened to return things in.
    return {
        "schemas": [
            {
                "name": schema.name,
                "tables": [
                    {
                        "name": table.name,
                        "columns": [
                            {
                                "name": column.name,
                                "type": column.type,
                                "nullable": column.nullable,
                                "default": column.default,
                            }
                            for column in sorted(table.columns, key=lambda c: c.name)
                        ],
                        "primary_key": sorted(table.primary_key),
                        "foreign_keys": [
                            {
                                "constrained_columns": sorted(fk.constrained_columns),
                                "referred_table": fk.referred_table,
                                "referred_columns": sorted(fk.referred_columns),
                                "referred_schema": fk.referred_schema,
                            }
                            for fk in sorted(
                                table.foreign_keys,
                                key=lambda fk: (fk.referred_table, tuple(sorted(fk.constrained_columns))),
                            )
                        ],
                        "indexes": [
                            {
                                "name": index.name,
                                "columns": sorted(index.columns),
                                "unique": index.unique,
                            }
                            for index in sorted(
                                table.indexes, key=lambda i: (i.name or "", tuple(sorted(i.columns)))
                            )
                        ],
                    }
                    for table in sorted(schema.tables, key=lambda t: t.name)
                ],
                "views": sorted(schema.views),
            }
            for schema in sorted(metadata.schemas, key=lambda s: s.name)
        ]
    }
