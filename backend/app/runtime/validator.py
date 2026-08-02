"""
app/runtime/validator.py

Whitelist-based SQL validator.

Design principle:
  Classify FIRST, then apply type-specific rules.
  Unknown statements are REJECTED by default.
  SELECT / INSERT / UPDATE / DELETE / DDL pass through to execution --
  DDL is gated by its own permission (execution:ddl, or the blanket
  execution:execute) and always requires confirmation, same mechanism as
  destructive DML.

This is safer than a blacklist: any new SQL command that isn't explicitly
classified as a safe type will be blocked automatically rather than
slipping through an incomplete deny-list.

Dangerous patterns within otherwise-valid DML are still detected and blocked
(pg_sleep abuse, COPY PROGRAM, multiple statements, etc.).
"""

import re

import sqlparse
from sqlparse.tokens import Comment, String

from app.runtime.classifier import StatementType, classify
from app.runtime.models import ValidationResult

# ---------------------------------------------------------------------------
# Allowed statement types for execution
# ---------------------------------------------------------------------------

_ALLOWED_TYPES: frozenset[StatementType] = frozenset(
    {
        StatementType.SELECT,
        StatementType.INSERT,
        StatementType.UPDATE,
        StatementType.DELETE,
        StatementType.DDL,
    }
)

# ---------------------------------------------------------------------------
# Dangerous patterns to block inside otherwise-valid DML
# ---------------------------------------------------------------------------

# These patterns are blocked even when embedded inside a SELECT/INSERT/etc.
# because they can be used for DoS, privilege escalation, or data exfiltration.
_DANGEROUS_PATTERNS: list[tuple[re.Pattern, str]] = [
    (
        re.compile(r"\bpg_sleep\s*\(", re.IGNORECASE),
        "pg_sleep() is not permitted (DoS risk)",
    ),
    (
        re.compile(r"\bpg_cancel_backend\s*\(", re.IGNORECASE),
        "pg_cancel_backend() is not permitted",
    ),
    (
        re.compile(r"\bpg_terminate_backend\s*\(", re.IGNORECASE),
        "pg_terminate_backend() is not permitted",
    ),
    (
        # Currently unreachable: a statement starting with COPY classifies as
        # UNKNOWN, so validate() rejects it at the classification step before
        # this scan runs. Kept as defence-in-depth in case COPY is ever
        # classified rather than rejected -- but the whitelist, not this
        # pattern, is what actually blocks COPY today.
        re.compile(r"\bcopy\s+\w.*\bprogram\b", re.IGNORECASE | re.DOTALL),
        "COPY PROGRAM is not permitted (RCE risk)",
    ),
    (
        re.compile(r"\bdblink\s*\(", re.IGNORECASE),
        "dblink() is not permitted",
    ),
    (
        re.compile(r"\blo_import\s*\(", re.IGNORECASE),
        "lo_import() is not permitted",
    ),
    (
        re.compile(r"\blo_export\s*\(", re.IGNORECASE),
        "lo_export() is not permitted",
    ),
    (
        # MySQL/MariaDB. Writes a file on the *database server's* filesystem,
        # which puts it outside everything this system can control: the
        # confirmation step exists so a destructive statement can be
        # previewed and rolled back, and neither is possible for a file. A
        # rollback does not unwrite it.
        #
        # It is also a straightforward exfiltration primitive -- the contents
        # of any readable table, written to a path the caller chooses -- so
        # it is refused outright rather than routed through confirmation.
        # `SELECT ... INTO <table>` is different and *is* confirmable; the
        # classifier treats it as DDL.
        #
        # Servers with secure_file_priv set already block this, but that is
        # the customer's configuration, not ours, and it must not be what
        # this depends on.
        re.compile(r"\bINTO\s+(OUTFILE|DUMPFILE)\b", re.IGNORECASE),
        "SELECT ... INTO OUTFILE/DUMPFILE is not permitted (writes a file on the database server)",
    ),
]

# DDL keywords that are never allowed, even inside DML (SQL injection signal)
_DDL_INJECTION_PATTERN = re.compile(
    r"\b(DROP|TRUNCATE|ALTER\s+TABLE|ALTER\s+ROLE|CREATE\s+USER|GRANT|REVOKE)\b",
    re.IGNORECASE,
)


def _code_only(sql: str) -> str:
    """
    Return *sql* with string literals and comments blanked out.

    Every pattern scan below is looking for dangerous *code* -- a GRANT
    smuggled into a SELECT, a pg_sleep() call. The same words occurring
    inside quoted data are not code, and rejecting them breaks ordinary
    queries: ``WHERE scrap_reason = 'DROP'``, ``WHERE description LIKE
    '%pg_sleep%'``, ``SET note = 'please truncate the log'``. On an
    industrial schema -- scrap and reject codes, maintenance notes, permit
    records, drop-test results -- those are common queries, not attacks.

    Blanking (rather than deleting) keeps adjacent tokens from fusing into
    a word that wasn't in the original, e.g. ``a'DROP'b`` -> ``a b``, not
    ``ab``.
    """
    try:
        parsed = sqlparse.parse(sql)
    except Exception:
        # Unparseable input is rejected upstream anyway; scanning the raw
        # text here is the conservative fallback.
        return sql

    if not parsed:
        return sql

    return "".join(
        " " if token.ttype is not None and (token.ttype in String or token.ttype in Comment)
        else token.value
        for token in parsed[0].flatten()
    )


def _is_meaningful_statement(fragment: str) -> bool:
    """
    True if *fragment* contains anything other than whitespace and comments.

    ``sqlparse.split()`` emits a trailing block comment as its own
    "statement", so an ordinary ``SELECT ...; /* note */`` would otherwise
    be rejected as two statements.
    """
    if not fragment.strip():
        return False
    return bool(_code_only(fragment).strip())


class SQLValidator:
    """
    Validates a SQL string before it is handed to the executor.

    Usage::

        validator = SQLValidator()
        result = validator.validate(sql)
        if not result.is_valid:
            raise SQLValidationError(result.errors)

    The validator is stateless and thread-safe.
    """

    def validate(self, sql: str) -> ValidationResult:
        """
        Validate *sql* and return a structured ``ValidationResult``.

        Steps:
        1. Blank / empty check
        2. Multiple-statement detection
        3. Classification (UNKNOWN / DDL → immediate reject)
        4. Dangerous pattern scan
        5. DDL injection scan within DML
        """
        errors: list[str] = []

        # ------------------------------------------------------------------
        # 1. Blank check
        # ------------------------------------------------------------------
        stripped = sql.strip() if sql else ""
        if not stripped:
            return ValidationResult(
                is_valid=False,
                errors=["SQL statement is empty"],
                statement_type=StatementType.UNKNOWN.value,
            )

        # ------------------------------------------------------------------
        # 2. Multiple-statement detection
        #    sqlparse.split() respects string literals so ";" inside quotes
        #    won't fool it. We reject anything that contains more than one
        #    non-empty statement.
        # ------------------------------------------------------------------
        try:
            parts = [s for s in sqlparse.split(stripped) if _is_meaningful_statement(s)]
        except Exception:
            return ValidationResult(
                is_valid=False,
                errors=["Failed to parse SQL statement"],
                statement_type=StatementType.UNKNOWN.value,
            )

        if len(parts) > 1:
            return ValidationResult(
                is_valid=False,
                errors=["Multiple SQL statements in a single request are not permitted"],
                statement_type=StatementType.UNKNOWN.value,
            )

        # ------------------------------------------------------------------
        # 3. Classification
        # ------------------------------------------------------------------
        statement_type = classify(stripped)

        if statement_type == StatementType.UNKNOWN:
            return ValidationResult(
                is_valid=False,
                errors=["Unrecognised or unparseable SQL statement type"],
                statement_type=statement_type.value,
            )

        if statement_type not in _ALLOWED_TYPES:
            return ValidationResult(
                is_valid=False,
                errors=[f"Statement type '{statement_type.value}' is not permitted"],
                statement_type=statement_type.value,
            )

        # ------------------------------------------------------------------
        # 4. Dangerous function / clause scan
        #    Scanned against code only -- see _code_only() for why quoted
        #    data must not trigger these.
        # ------------------------------------------------------------------
        code = _code_only(stripped)

        for pattern, message in _DANGEROUS_PATTERNS:
            if pattern.search(code):
                errors.append(message)

        # ------------------------------------------------------------------
        # 5. DDL injection inside DML (e.g. SELECT … ; DROP TABLE users --)
        #    Note: multi-statement is already caught above, but inline DDL
        #    mixed into a single tokenised statement is caught here. Doesn't
        #    apply when the statement itself IS legitimately classified as
        #    DDL (e.g. a standalone DROP TABLE) -- that's not an injection,
        #    it's the statement, and permission/confirmation gating handles
        #    whether it's actually allowed to run.
        # ------------------------------------------------------------------
        if statement_type != StatementType.DDL:
            if _DDL_INJECTION_PATTERN.search(code):
                errors.append(
                    "DDL keywords (DROP, TRUNCATE, ALTER ROLE, CREATE USER, GRANT, REVOKE) "
                    "are not permitted within a DML statement"
                )

        if errors:
            return ValidationResult(
                is_valid=False,
                errors=errors,
                statement_type=statement_type.value,
            )

        return ValidationResult(
            is_valid=True,
            errors=[],
            statement_type=statement_type.value,
        )
