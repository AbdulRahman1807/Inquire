"""
Deciding whether two result sets are the same answer.

This is the scoring rule for the whole evaluation, so it is worth being
precise about what it does and does not accept. Everything else in `evals`
is plumbing; a wrong comparator here would produce a number that looks like
a measurement and isn't.

**Execution match, not string match.** There are many correct SQL statements
for one question -- `JOIN` order, subquery vs CTE, `COUNT(*)` vs
`COUNT(id)`, aliasing. Comparing SQL text would score style, not
correctness. So both statements are run and their results compared. This is
the standard approach for NL2SQL benchmarks and it is the only one that
survives contact with a model that writes correct SQL differently than the
person who wrote the reference.

**What is ignored:** column names (an alias is not a wrong answer), row
order when the question doesn't ask for one, the difference between Decimal,
int and float representations of the same number, and *extra* columns.

Extra columns were not forgiven at first, and the first real run showed why
they must be: nine of its failures were `SELECT *` against a reference that
named two columns. The reference lists what is needed to demonstrate the
answer, not the only acceptable projection -- scoring it exactly measured the
reference author's column choices rather than the model's correctness. See
`compare` for the rule and for where strictness is kept.

**What is not ignored:** missing columns, wrong values, wrong row counts, and
row order when the question does imply one ("top 5", "most recent"). A top-5
whose five rows are in the wrong order has not produced a top 5.

**The known blind spot:** two wrong queries can agree. A question whose
verified SQL returns no rows is nearly worthless as a test, because a
generated query that is wrong in a completely different way also returns no
rows and scores a pass. `validate_cases` in runner.py refuses to let a case
like that into the set silently.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from itertools import permutations
from math import perm

#: Numbers this close are the same answer. Wide enough to absorb float vs
#: Decimal and a different order of summation; far too tight to let a
#: genuinely different figure through.
NUMERIC_TOLERANCE = 1e-6

Row = dict[str, object]


@dataclass(frozen=True)
class ResultSet:
    columns: list[str]
    rows: list[Row]


@dataclass(frozen=True)
class Comparison:
    matched: bool
    reason: str


def _normalise(value: object) -> object:
    """
    Reduce a cell to something two drivers can be compared on.

    Numbers become floats so `Decimal('12.50')`, `12.5` and `12` compare
    equal -- the same quantity written three ways is one answer. Dates
    become ISO strings so a `date` and a `datetime` at midnight don't
    disagree about a day. Everything else is compared as text, which is
    blunt but predictable.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        # Tagged as text, and checked before the numeric branch, for two
        # reasons that both bite: bool is a subclass of int in Python, so
        # float(True) is 1.0 -- and even returning the bool unchanged is not
        # enough, because `True == 1.0` is also True. Only a value that
        # cannot compare equal to a number keeps a flag column from scoring
        # the same as a count of one.
        return f"bool:{value}"
    if isinstance(value, Decimal | int | float):
        return float(value)
    if isinstance(value, datetime):
        # A timestamp at exactly midnight is reduced to its date, so
        # `CAST(inspection_date AS DATE)` and a DATE column agree -- both are
        # correct answers to "which day". Any non-zero time is kept in full,
        # so this only ever merges values that denote the same instant.
        if (value.hour, value.minute, value.second, value.microsecond) == (0, 0, 0, 0):
            return value.date().isoformat()
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _row_tuple(row: Row, columns: list[str]) -> tuple:
    return tuple(_normalise(row.get(column)) for column in columns)


def _rows_equal(left: tuple, right: tuple) -> bool:
    if len(left) != len(right):
        return False
    for a, b in zip(left, right):
        if isinstance(a, float) and isinstance(b, float):
            if abs(a - b) > NUMERIC_TOLERANCE:
                return False
        elif a != b:
            return False
    return True


def _sort_key(row: tuple) -> tuple:
    """
    Order rows deterministically for an unordered comparison.

    Values are compared as `(type-name, text)` because a column can hold
    both numbers and NULLs, and Python refuses to order None against a
    float. Sorting by a stable string form sidesteps that without changing
    which rows are present.
    """
    return tuple((type(v).__name__, str(v)) for v in row)


#: Ceiling on the column arrangements tried when a result carries extras.
#: Beyond this the search is abandoned rather than allowed to dominate a run.
_MAX_PROJECTIONS = 50_000


def _rows_match(expected_rows: list[tuple], actual_rows: list[tuple], ordered: bool) -> bool:
    if not ordered:
        expected_rows = sorted(expected_rows, key=_sort_key)
        actual_rows = sorted(actual_rows, key=_sort_key)
    return all(_rows_equal(w, g) for w, g in zip(expected_rows, actual_rows))


def compare(
    expected: ResultSet,
    actual: ResultSet,
    *,
    ordered: bool = False,
) -> Comparison:
    """
    Whether *actual* answers the question as well as *expected* does.

    `ordered` should be True whenever the question implies a sequence --
    "the five most recent", "ranked by" -- and False otherwise. Getting this
    wrong in either direction weakens the test: demanding an order the
    question never asked for fails correct answers, and not demanding one it
    did asks for lets a scrambled top-5 pass.

    ## Extra columns are forgiven

    A result carrying *more* columns than the reference passes, so long as
    every reference column is present with matching values. This is a
    deliberate loosening, made after the first real run: nine of its failures
    were `SELECT *` where the reference happened to name two columns --

        "Which parts need reordering?"
        reference: SELECT part_name ...
        model:     SELECT * FROM inventory_parts WHERE ...

    -- and the model's answer is arguably the better one for a person. The
    reference names the columns needed to *demonstrate* the answer, not the
    only acceptable projection, and scoring against it exactly measured my
    column choices rather than the model's correctness.

    Missing columns still fail. So do wrong values, wrong row counts, and
    wrong order where the question implied one.

    ## Where strictness is kept

    When the column *counts* match, comparison stays positional. Only a
    result with extras triggers the search for the reference's columns among
    them. Otherwise, with names ignored as they must be, a two-column result
    holding `(2, 1)` would be matched against a reference of `(1, 2)` by
    simply pairing the columns the other way round -- accepting data that is
    genuinely different as though it were the same answer.
    """
    if len(actual.columns) < len(expected.columns):
        return Comparison(
            False,
            f"expected at least {len(expected.columns)} column(s) "
            f"{expected.columns}, got {len(actual.columns)} {actual.columns}",
        )

    if len(expected.rows) != len(actual.rows):
        return Comparison(
            False, f"expected {len(expected.rows)} row(s), got {len(actual.rows)}"
        )

    expected_rows = [_row_tuple(row, expected.columns) for row in expected.rows]
    positional = [_row_tuple(row, actual.columns[: len(expected.columns)]) for row in actual.rows]

    if len(actual.columns) == len(expected.columns):
        if _rows_match(expected_rows, positional, ordered):
            return Comparison(True, "match")
    else:
        arrangements = perm(len(actual.columns), len(expected.columns))
        if arrangements > _MAX_PROJECTIONS:
            return Comparison(
                False,
                f"{len(actual.columns)} columns returned for a "
                f"{len(expected.columns)}-column question -- too many arrangements to check",
            )
        for combination in permutations(actual.columns, len(expected.columns)):
            candidate = [_row_tuple(row, list(combination)) for row in actual.rows]
            if _rows_match(expected_rows, candidate, ordered):
                return Comparison(
                    True,
                    f"match (reference columns found among {len(actual.columns)} returned)",
                )

    # Report against the leading columns: the most legible diff available,
    # and the arrangement a reader will look at first.
    if not ordered:
        expected_rows = sorted(expected_rows, key=_sort_key)
        positional = sorted(positional, key=_sort_key)

    for index, (want, got) in enumerate(zip(expected_rows, positional)):
        if not _rows_equal(want, got):
            return Comparison(
                False,
                f"row {index} differs{' (order matters here)' if ordered else ''}: "
                f"expected {want}, got {got}",
            )

    return Comparison(False, "columns returned do not carry the reference's values")
