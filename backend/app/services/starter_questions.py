"""
app/services/starter_questions.py

The questions suggested on an empty chat, built from the tables the person may
use. Plain rules rather than a model: they are shown every time a chat is
opened, and must never suggest a change to the data.
"""

import re
from collections import Counter

from app.models.schema_snapshot import DatabaseTable

MAX_QUESTIONS = 4


def _words(name: str) -> str:
    """'production_orders' and 'ProductionOrders' both read as 'production orders'."""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|[_\s-]+", " ", name).strip().lower()


def _is_plural(words: str) -> bool:
    return re.search(r"[^aious]s$", words) is not None or words.endswith(("ies", "es"))


def _breakdown(table: DatabaseTable) -> str | None:
    # A column with a fixed set of values is one worth grouping by.
    columns = sorted(
        (c.name for c in table.columns if " IN (" in c.type), key=lambda n: (n != "status", n)
    )
    if not columns:
        return None
    name, column = _words(table.name), _words(columns[0])
    if _is_plural(name):
        return f"How many {name} are there for each {column}?"
    return f"How many records in {name} are there for each {column}?"


def _recent(table: DatabaseTable) -> str | None:
    if not any(c.type.upper().startswith(("TIMESTAMP", "DATETIME")) for c in table.columns):
        return None
    name = _words(table.name)
    if _is_plural(name):
        return f"Show the 10 most recent {name}"
    return f"Show the 10 most recent records in {name}"


def _count(table: DatabaseTable) -> str:
    name = _words(table.name)
    if _is_plural(name):
        return f"How many {name} are there?"
    return f"How many records are in {name}?"


def build_starter_questions(tables: list[DatabaseTable]) -> list[str]:
    # The tables most linked to others are usually what the database is about;
    # leftovers such as migration tables have no links and come last.
    links = Counter(fk.referred_table for t in tables for fk in t.foreign_keys)
    ranked = sorted(tables, key=lambda t: (-links[t.name] - len(t.foreign_keys), t.name))

    questions: list[str] = []
    used: set[int] = set()
    # A different table each time while there are enough, then any that are left.
    for reuse in (False, True):
        for kind in (_breakdown, _recent, _count, _breakdown, _count):
            for index, table in enumerate(ranked):
                question = None if index in used and not reuse else kind(table)
                if question and question not in questions:
                    questions.append(question)
                    used.add(index)
                    break
    return questions[:MAX_QUESTIONS]
