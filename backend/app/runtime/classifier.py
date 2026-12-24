"""
app/runtime/classifier.py

SQL statement classifier — the single source of truth for statement type
detection across the entire Runtime subsystem.

The classifier runs BEFORE the validator. Everything downstream
(validator, permissions, executor, history) consumes the type it returns.
"""

import enum

import sqlparse
from sqlparse.sql import Statement
from sqlparse.tokens import Keyword, Keyword as KeywordDDL


class StatementType(str, enum.Enum):
    """
    Canonical SQL statement classification.

    Used by:
    - SQLValidator   — determines which validation rules apply
    - RuntimePermissionChecker — maps type to required permission code
    - SQLExecutor    — determines wrap strategy (subquery pagination for SELECT)
    - QueryExecution ORM model — stored in history
    """

    SELECT = "SELECT"
    INSERT = "INSERT"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    DDL = "DDL"
    UNKNOWN = "UNKNOWN"


# DDL keywords recognised by the classifier.
# This set is intentionally conservative — only the most common DDL entry
# points. The validator then applies a whitelist on top.
_DDL_KEYWORDS: frozenset[str] = frozenset(
    {
        "CREATE",
        "ALTER",
        "DROP",
        "TRUNCATE",
        "COMMENT",
        "RENAME",
        "GRANT",
        "REVOKE",
    }
)

_DML_MAP: dict[str, StatementType] = {
    "SELECT": StatementType.SELECT,
    "INSERT": StatementType.INSERT,
    "UPDATE": StatementType.UPDATE,
    "DELETE": StatementType.DELETE,
}

# Data-modifying keywords that can appear somewhere other than the front of
# a statement:
#   - inside a CTE body, e.g. ``WITH d AS (DELETE FROM t RETURNING *) SELECT
#     * FROM d``. Postgres (and other engines) allow INSERT/UPDATE/DELETE
#     inside a WITH clause, not just SELECT.
#   - inside a MERGE branch, e.g. ``WHEN MATCHED THEN UPDATE SET ...``.
# In both cases the leading keyword (WITH / MERGE) says nothing about what
# the statement actually does, so classifying on it alone would let a write
# bypass write permissions and the confirmation step entirely, since both
# are keyed off StatementType.
_WRITE_KEYWORDS: dict[str, StatementType] = {
    "INSERT": StatementType.INSERT,
    "UPDATE": StatementType.UPDATE,
    "DELETE": StatementType.DELETE,
}

# When such a statement contains more than one kind of write, classify by
# the most dangerous one present -- that determines the permission required
# and guarantees confirmation is still requested.
_WRITE_PRIORITY: tuple[StatementType, ...] = (
    StatementType.DELETE,
    StatementType.UPDATE,
    StatementType.INSERT,
)


def classify(sql: str) -> StatementType:
    """
    Classify a SQL string into a ``StatementType``.

    Uses sqlparse to tokenise the statement and inspect the first meaningful
    keyword. Two leading keywords don't determine the statement's effect on
    their own and are inspected further:

    - WITH: if any CTE body contains a writable statement
      (INSERT/UPDATE/DELETE), classify by that verb rather than as SELECT —
      see ``_classify_with``.
    - MERGE: classify by the most dangerous verb across its WHEN branches —
      see ``_classify_merge``.

    Returns UNKNOWN for empty strings, unparseable input, or multi-statement
    input where the first statement type cannot be determined.
    """
    if not sql or not sql.strip():
        return StatementType.UNKNOWN

    try:
        parsed: list[Statement] = sqlparse.parse(sql.strip())
    except Exception:
        return StatementType.UNKNOWN

    if not parsed:
        return StatementType.UNKNOWN

    # Inspect the first statement only. Multiple statements are caught later
    # by the validator.
    first: Statement = parsed[0]
    first_keyword = _extract_first_keyword(first)

    if first_keyword is None:
        return StatementType.UNKNOWN

    upper = first_keyword.upper()

    if upper == "WITH":
        result = _classify_with(first)
    elif upper == "MERGE":
        result = _classify_merge(first)
    elif upper in _DML_MAP:
        result = _DML_MAP[upper]
    elif upper in _DDL_KEYWORDS:
        result = StatementType.DDL
    else:
        return StatementType.UNKNOWN

    # A SELECT carrying INTO is not a read. `SELECT * INTO t FROM x` creates
    # a table; MySQL's `SELECT ... INTO OUTFILE` writes a file on the
    # database server. Both were classified SELECT here, which meant they
    # executed on a single call with no confirmation step anywhere.
    #
    # What actually blocked them was the executor wrapping every SELECT in a
    # subquery, where INTO is a syntax error. That is an accident, not a
    # control, and it stopped being sufficient once self-correction landed:
    # a rejected statement now goes back to the model *with the error*, and
    # any correction it returns still classifies as SELECT, so it passes the
    # repair's scope guard. The accident was the only thing in the way and
    # the repair loop is capable of working around it.
    if result is StatementType.SELECT and _selects_into(first):
        return StatementType.DDL

    return result


def _selects_into(statement: Statement) -> bool:
    """
    True if a read-shaped statement contains an INTO clause anywhere.

    Only Keyword-typed tokens count, so `WHERE note = 'INTO'` and a column
    named "into" are not matches -- the same reasoning that keeps the
    validator's scans off raw text.

    Subqueries are included deliberately. `SELECT * FROM (SELECT a INTO f
    FROM t) x` puts the INTO out of top-level position without making it any
    less of a write, and there is no legitimate query this costs: a SELECT
    that reads data has no reason to contain INTO at any depth.

    This runs only on statements that already classified as SELECT, so
    `INSERT INTO` and `MERGE INTO` never reach it.
    """
    for token in statement.flatten():
        if token.ttype in Keyword and token.normalized.upper() == "INTO":
            return True
    return False


def _classify_with(statement: Statement) -> StatementType:
    """
    Classify a WITH statement, accounting for writable CTEs.

    A plain ``WITH x AS (SELECT ...) SELECT ...`` contains no
    INSERT/UPDATE/DELETE tokens and is classified SELECT as before. A
    writable CTE like ``WITH d AS (DELETE FROM t RETURNING *) SELECT * FROM d``
    is classified DELETE instead, so it still requires delete permission and
    confirmation.
    """
    found = _write_verbs_in(statement)

    for candidate in _WRITE_PRIORITY:
        if candidate in found:
            return candidate

    return StatementType.SELECT


def _classify_merge(statement: Statement) -> StatementType:
    """
    Classify a MERGE by the most dangerous verb across its WHEN branches.

    MERGE is the ANSI upsert, and it has no single fixed effect: what it
    does is whatever its branches say (``WHEN MATCHED THEN UPDATE ...``,
    ``WHEN NOT MATCHED THEN INSERT ...``, and in some dialects ``WHEN
    MATCHED THEN DELETE``). Classifying by the most dangerous branch present
    means the caller needs that verb's permission and still gets the
    confirmation step -- the same reasoning as a writable CTE above.

    A MERGE with no recognisable branch verb isn't valid SQL, so return
    UNKNOWN and let the validator reject it rather than guess at a verb.
    """
    found = _write_verbs_in(statement)

    for candidate in _WRITE_PRIORITY:
        if candidate in found:
            return candidate

    return StatementType.UNKNOWN


def target_table(sql: str) -> str | None:
    """
    Best-effort name of the table a write statement targets, with its schema
    when the statement gives one ("public.machines").

    Used for display only -- "this will change 1,247 rows in
    production_orders" reads very differently to a plant operator than
    "1,247 rows". Nothing about execution, permissions, or safety depends
    on this, so a miss returns None and the caller simply omits the name.
    That tolerance is the point: guessing wrong here costs a phrase, and
    the function is deliberately not clever enough to be worth trusting
    with anything more.

    Handles the four shapes that matter: DELETE FROM t, UPDATE t SET,
    INSERT INTO t, MERGE INTO t.
    """
    if not sql or not sql.strip():
        return None

    try:
        parsed = sqlparse.parse(sql.strip())
    except Exception:
        return None

    if not parsed:
        return None

    expecting_name = False
    parts: list[str] = []
    for token in parsed[0].flatten():
        if token.is_whitespace or (token.ttype is not None and "Comment" in str(token.ttype)):
            continue

        if expecting_name:
            # Double-quoted names arrive as String.Symbol, not Name.
            if token.ttype is not None and (
                "Name" in str(token.ttype) or "Symbol" in str(token.ttype)
            ):
                parts.append(token.value.strip('"`[]'))
                expecting_name = False
                continue
            # Anything else immediately after the introducer means this
            # isn't a shape we understand -- e.g. `DELETE FROM (subquery)`.
            return None

        if parts:
            if token.value != ".":
                break
            expecting_name = True
            continue

        if token.ttype is None:
            continue

        normalized = token.normalized.upper()
        introduces_target = (
            "Keyword" in str(token.ttype) and normalized in {"FROM", "INTO"}
        ) or ("DML" in str(token.ttype) and normalized == "UPDATE")

        if introduces_target:
            expecting_name = True

    return ".".join(parts) or None


def _write_verbs_in(statement: Statement) -> set[StatementType]:
    """
    Every INSERT/UPDATE/DELETE keyword appearing anywhere in *statement*.

    Only DML-typed tokens count, so the same words occurring inside a string
    literal or an identifier (``WHERE reason = 'DELETE'``) are ignored.
    """
    found: set[StatementType] = set()
    for token in statement.flatten():
        if token.is_whitespace:
            continue
        ttype = token.ttype
        if ttype is None or "DML" not in str(ttype):
            continue
        write_type = _WRITE_KEYWORDS.get(token.normalized.upper())
        if write_type is not None:
            found.add(write_type)
    return found


def _extract_first_keyword(statement: Statement) -> str | None:
    """
    Walk the token list and return the first non-whitespace, non-comment
    token that is a keyword-type token.
    """
    for token in statement.flatten():
        if token.is_whitespace:
            continue
        # sqlparse ttype hierarchy: tokens.Keyword, tokens.Keyword.DML, etc.
        ttype = token.ttype
        if ttype is not None and str(ttype).startswith("Token.Keyword"):
            return token.normalized
        # Also catch DML tokens (sqlparse classifies SELECT/INSERT etc. as DML)
        if ttype is not None and "DML" in str(ttype):
            return token.normalized
        # DDL tokens
        if ttype is not None and "DDL" in str(ttype):
            return token.normalized
    return None
