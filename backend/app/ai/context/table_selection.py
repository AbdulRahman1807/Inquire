"""
Chooses which tables to describe to the model when a database is too large to
describe all of them.

Plain word matching rather than a model, so it costs no request. It can miss a
table named nothing like the question, so what is left out is still listed by
name, and naming a table always brings it in.
"""

import re
from collections import Counter
from dataclasses import replace
from math import log

from app.ai.context.schema_context import SchemaContext, TableContext
from app.ai.context.serializer import serialize_table

#: Roughly 4,000 tokens. A database that fits is always sent whole.
MAX_SCHEMA_LENGTH = 12_000

#: The same for the business terms, on top of the tables.
MAX_TERMS_LENGTH = 4_000

_STOPWORDS = frozenset(
    "a all an and any are as at be by did do does each for from get give had has have how i in is "
    "it its last list many me most much my not of on or our per show than that the their them "
    "there these they this to was we were what when where which who why will with you".split()
)


def _words(text: str) -> set[str]:
    """Lower-case words, split at underscores and capitals, without a plural ending."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text)
    words = set(re.findall(r"[^\W_]+", spaced.lower())) - _STOPWORDS
    return {re.sub(r"ies$", "y", w) if w.endswith("ies") else _singular(w) for w in words}


def _singular(word: str) -> str:
    if re.search(r"(ss|x|ch|sh)es$", word):
        return word[:-2]
    return word[:-1] if re.search(r"[^sui]s$", word) else word


def _match(word: str, words: set[str]) -> str | None:
    """The one of *words* that *word* means: itself, or a longer or shorter form of it."""
    if word in words:
        return word
    if len(word) < 5:
        return None
    # "reordering" and "reorder", "shipping" and "shipping_cost".
    return next(
        (w for w in sorted(words) if len(w) >= 5 and (w.startswith(word) or word.startswith(w))),
        None,
    )


def select_tables(context: SchemaContext, question: str, *, earlier: str = "") -> SchemaContext:
    """
    *context* cut down to the tables that best fit *question*, or unchanged
    when all of it fits. *earlier* is the recent conversation: it counts for
    less, but a follow-up such as "and by month?" has nothing else to go on.
    """
    asked = _words(f"{question} {earlier}")
    meant = {term: note for term, note in context.terms.items() if _words(term) <= asked}
    if sum(len(term) + len(note) for term, note in context.terms.items()) > MAX_TERMS_LENGTH:
        context = replace(context, terms=meant)

    sizes = {id(table): len(serialize_table(table)) for table in context.tables}
    if sum(sizes.values()) <= MAX_SCHEMA_LENGTH:
        return context

    chosen: set[int] = set()
    room = MAX_SCHEMA_LENGTH
    # What a term means often names the table it is about.
    ranked = _ranked(context.tables, question, " ".join([earlier, *meant.values()]))
    for table in ranked:
        # The best match goes in whatever its size.
        if not chosen or sizes[id(table)] <= room:
            chosen.add(id(table))
            room -= sizes[id(table)]

    return replace(
        context,
        tables=[table for table in context.tables if id(table) in chosen],
        not_shown=[(t.schema_name, t.name) for t in ranked if id(t) not in chosen],
    )


def _ranked(tables: list[TableContext], question: str, earlier: str) -> list[TableContext]:
    names = [_words(table.name) for table in tables]
    columns = [_words(" ".join(table.columns)) for table in tables]
    notes = [_words(" ".join(table.notes.values())) for table in tables]
    in_names = Counter(word for words in names for word in words)
    in_columns = Counter(word for words in columns for word in words)
    in_notes = Counter(word for words in notes for word in words)

    def score(index: int, text: str) -> float:
        table = tables[index]
        total = 0.0
        for word in _words(text):
            # A word found in every table says nothing about which one is meant.
            if found := _match(word, names[index]):
                total += 3 * log(1 + len(tables) / in_names[found])
            elif len(word) >= 5 and word in table.name.lower():
                total += 3  # Names run together, such as "custorders".
            if found := _match(word, columns[index]):
                total += log(1 + len(tables) / in_columns[found])
            if found := _match(word, notes[index]):
                total += 2 * log(1 + len(tables) / in_notes[found])
        if re.search(rf"(?<!\w){re.escape(table.name.lower())}(?!\w)", text.lower()):
            total += 100  # Named outright.
        return total

    scores = [3 * score(i, question) + score(i, earlier) for i in range(len(tables))]

    # Tables joined to a good match are often needed to answer, and the most
    # joined ones are the best guess when no word matched at all.
    position = {(table.schema_name, table.name): i for i, table in enumerate(tables)}
    points_to = [
        {position[link] for link in table.linked if link in position} - {i}
        for i, table in enumerate(tables)
    ]
    pointed_at_by = Counter(j for links in points_to for j in links)

    joined = [0.0] * len(tables)
    for i, links in enumerate(points_to):
        for j in links:
            joined[j] = max(joined[j], scores[i] / 2)
            # Shared out, or a table everything points to brings in everything.
            joined[i] = max(joined[i], scores[j] / (1 + pointed_at_by[j]))

    order = sorted(
        range(len(tables)),
        key=lambda i: (
            -max(scores[i], joined[i]),
            -pointed_at_by[i] - len(points_to[i]),
            tables[i].name,
        ),
    )
    return [tables[i] for i in order]
