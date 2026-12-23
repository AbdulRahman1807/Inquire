"""
app/runtime/dialects/base.py

Per-database execution behaviour, and an honest statement of what each
database can actually guarantee.

Why this exists
---------------
Connecting to a database and reading its schema is already dialect-agnostic:
SQLAlchemy's Inspector does it, and app/connectors/sqlalchemy_connector.py
drives anything SQLAlchemy has a dialect for. *Executing* was not -- the
executor was written against PostgreSQL and grew four `if dialect.name ==
"postgresql"` branches, which is how "MySQL has no statement timeout at all"
survived unnoticed for so long. Nothing rejected MySQL; it just quietly
dropped the one control that stops a runaway query.

That is the failure mode this module is shaped to prevent. A dialect does
not merely provide syntax, it *declares what it can guarantee*, and the
runtime refuses to imply a guarantee no one implemented. An unimplemented
database degrades to fewer guarantees; it never silently degrades to fewer
guarantees while claiming the same ones.

Capabilities, not names
-----------------------
The differences between databases here are not stylistic. They are
differences in what is possible:

- PostgreSQL's `statement_timeout` bounds *every* statement.
- MySQL's `max_execution_time` bounds *only read-only SELECTs*. It will not
  stop a runaway UPDATE. This is a documented server limitation, not an
  oversight we can code around.
- SQL Server has no server-side statement timeout at all. A client-side
  driver timeout stops the client waiting; the query keeps running on the
  server.

So "does this connection bound a runaway query?" has three answers, not two,
and callers that care about the security story have to be able to ask. They
ask `capabilities.timeout_scope`, never `dialect.name`.

Adding a database
-----------------
Subclass ExecutionDialect, declare capabilities truthfully, register it in
registry.py. There is no fallback and no generic implementation: a database
without a dialect here is refused, not approximated, because a connection
that succeeds is read as one this system stands behind.

Every capability defaults to its least capable value, so a new dialect
starts out claiming nothing and each claim has to be added deliberately.
Declaring one you have not verified against a real server of that database
is the single failure this design cannot catch for you.
"""

from __future__ import annotations

import enum
from abc import ABC, abstractmethod
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.runtime.exceptions import ExecutionError


READ_ONLY_MESSAGE = (
    "This was blocked because it would change or lock data, and it was run as a "
    "read-only query. Nothing was changed."
)


#: Not the database's own text: MySQL's names the login and its host.
DATABASE_PERMISSION_MESSAGE = (
    "The database refused this: the login this connection uses isn't allowed to do it. "
    "Ask an administrator to check the connection's access."
)


class TimeoutScope(str, enum.Enum):
    """Which statements a database can enforce a server-side time limit on."""

    ALL_STATEMENTS = "all_statements"
    """Reads and writes alike. PostgreSQL's statement_timeout."""

    SELECT_ONLY = "select_only"
    """Reads only; a long-running write is unbounded. MySQL's max_execution_time."""

    NONE = "none"
    """
    No server-side limit available. Any bound is client-side only, which
    stops this process waiting but leaves the query running on the server.
    """


@dataclass(frozen=True)
class DialectCapabilities:
    """
    What a database can actually be relied on to do.

    Every field defaults to the least capable answer. A dialect that forgets
    to declare something therefore under-promises, which is the safe
    direction: the cost of wrongly claiming a guarantee is a runaway write
    or an unrolled-back preview, and the cost of wrongly denying one is a
    feature being unavailable.

    A capability is earned by verification against a real server of that
    database, not by reading its documentation. PostgreSQL is the only
    dialect here that currently has that, which is why it is the only one
    claiming more than the defaults.
    """

    timeout_scope: TimeoutScope = TimeoutScope.NONE

    transactional_preview: bool = False
    """
    Whether this database can, in principle, execute a write and roll it
    back so the change can be measured without applying it.

    False for anything unverified. A preview that fails to roll back applies
    a change the user has explicitly not confirmed yet -- the exact
    catastrophe the confirmation step exists to prevent -- so this is an
    opt-in claim requiring a rollback test against a real server of that
    database.

    "In principle" is doing real work in that sentence. On MySQL the answer
    depends on the *table*: InnoDB rolls back, MyISAM silently does not. So
    this flag is a necessary condition, not a sufficient one -- see
    ExecutionDialect.preview_blocker, which gets the final say per statement.
    """

    explain: bool = False
    """Whether explain_statement() returns something this database understands."""

    enforces_read_only: bool = False
    """
    Whether begin_read_only() makes the server itself refuse a write.

    Where this is False, a SELECT is only as harmless as the classifier
    believes it to be: a function with side effects would still run.
    """

    @property
    def bounds_writes(self) -> bool:
        """
        Whether a runaway *write* can be stopped by the server.

        The question the brief's "securing database write operations" half
        actually turns on, and the one that distinguishes PostgreSQL from
        MySQL here.
        """
        return self.timeout_scope is TimeoutScope.ALL_STATEMENTS


class ExecutionDialect(ABC):
    """
    How to execute against one family of database.

    Stateless and thread-safe: instances are shared. Everything needed for a
    decision arrives as an argument.
    """

    #: SQLAlchemy's own dialect name (engine.dialect.name), which is the key
    #: dialects are resolved by. Not our own enum -- keying off SQLAlchemy
    #: means any database it can drive is expressible here.
    name: str = ""

    capabilities: DialectCapabilities = DialectCapabilities()

    # ------------------------------------------------------------------
    # Timeouts
    # ------------------------------------------------------------------

    def apply_timeout(self, conn, timeout_seconds: int) -> None:
        """
        Bound the runtime of statements on *conn*, if this database can.

        Default: do nothing, matching TimeoutScope.NONE. Overriding this
        without also declaring a truthful timeout_scope is the mistake this
        module exists to make hard to commit.

        Implementations interpolate the timeout directly rather than binding
        it: SET and its equivalents do not accept bind parameters on any of
        the databases implemented here. That is safe because the value is an
        internally-computed int (validated 1-300 by ExecuteRequest) and
        never carries caller text -- int() coercion is the guard, and it is
        applied in every override.
        """
        return None

    # ------------------------------------------------------------------
    # Read-only and single-statement enforcement
    # ------------------------------------------------------------------

    def begin_read_only(self, conn) -> None:
        """
        Make the server refuse writes for the rest of this transaction.

        Default: do nothing, matching enforces_read_only=False.
        """
        return None

    def require_single_statement(self, conn) -> None:
        """
        Make the server refuse text containing more than one statement.

        The validator already rejects these, but it reads SQL with sqlparse,
        and sqlparse does not agree with every database about where a string
        ends. Text it sees as one SELECT can reach the server as `SELECT ...;
        COMMIT; DELETE ...`, and that COMMIT ends a read-only or preview
        transaction before the DELETE runs. Only the server's own parser can
        settle it.

        Default: do nothing. Right for pymysql, which refuses multiple
        statements unless asked for them (tests/test_dialect_mysql.py). SQL
        Server and Oracle inherit it unverified, so do not assume they are
        covered: a SQL Server batch may contain several statements.
        """
        return None

    # ------------------------------------------------------------------
    # Preview
    # ------------------------------------------------------------------

    def preview_blocker(self, conn, *, sql: str) -> str | None:
        """
        Why this specific statement must not be previewed, or None to allow.

        Runs after capabilities.transactional_preview has already said yes,
        and before anything is executed. It exists because on some databases
        rollback is a property of the *table*, not the server: MySQL's
        InnoDB rolls back and MyISAM silently does not, and no dialect-level
        flag can express "depends what you are writing to".

        Called with an open connection so an implementation can ask the
        database. Fail closed: return a reason whenever the answer is not a
        confident yes, including when the tables cannot be determined.
        Losing a row count costs the user a number; getting this wrong
        applies a write they have not approved.

        Default: allow, which is correct for a database where rollback is
        uniform. Anything else has to override.
        """
        return None

    # ------------------------------------------------------------------
    # Pagination
    # ------------------------------------------------------------------

    @abstractmethod
    def paginate(self, inner_sql: str, *, limit: int, offset: int) -> str:
        """
        Wrap *inner_sql* so it returns at most *limit* rows from *offset*.

        The statement arrives as opaque text and must leave as opaque text.
        It is the model's SQL, already stripped of a trailing terminator by
        the executor, and rewriting it beyond wrapping is the exact class of
        bug the subquery approach exists to avoid -- a `-- comment` on its
        last line swallowing whatever follows, a semicolon closing the
        enclosing statement early.

        Newlines around the wrapped statement are load-bearing for that
        reason. Every implementation must keep them.
        """

    # ------------------------------------------------------------------
    # Explain
    # ------------------------------------------------------------------

    def explain_statement(self, sql: str, *, analyze: bool) -> str:
        """Prefix *sql* with this database's EXPLAIN syntax."""
        return f"EXPLAIN {sql}"

    # ------------------------------------------------------------------
    # Error mapping
    # ------------------------------------------------------------------

    def map_error(self, exc: SQLAlchemyError, message: str) -> ExecutionError | None:
        """
        Recognise a database-specific error condition, or decline.

        Returning None means "no dialect-specific opinion" and hands the
        exception back to the executor's generic, exception-class-based
        mapping. Only conditions that cannot be told apart from the
        SQLAlchemy exception class alone belong here -- chiefly timeouts,
        which surface as an ordinary OperationalError and are distinguishable
        only by a vendor error code.

        Getting this wrong is not cosmetic. Before dialects were separated
        out, a non-PostgreSQL timeout fell through to "the database may be
        unavailable", which sends an operator to check the network for a
        query that simply ran too long.
        """
        return None

    # ------------------------------------------------------------------
    # Connection arguments
    # ------------------------------------------------------------------

    def connect_args(self, *, connect_timeout_seconds: int) -> dict:
        """
        DBAPI connect() arguments bounding how long *connecting* may take.

        The keyword differs per driver and an unrecognised one is a hard
        connect failure, not a warning: psycopg and pymysql take
        `connect_timeout`, pyodbc takes `timeout`, and some accept neither.
        Default is an empty dict -- no bound, but a connection that works.
        """
        return {}

    # ------------------------------------------------------------------
    # Helpers for subclasses
    # ------------------------------------------------------------------

    @staticmethod
    def _limit_offset(inner_sql: str, *, limit: int, offset: int) -> str:
        """
        The LIMIT n OFFSET m form, shared by most non-Microsoft databases.

        int() on both values is the whole guard: they are the only things
        interpolated into the statement and neither can carry caller text.
        """
        return (
            f"SELECT * FROM (\n{inner_sql}\n) AS _inquire_wrap "
            f"LIMIT {int(limit)} OFFSET {int(offset)}"
        )

    @staticmethod
    def _set(conn, statement: str) -> None:
        """Run a session/transaction settings statement."""
        conn.execute(text(statement))

    @staticmethod
    def _vendor_code(exc: SQLAlchemyError):
        """
        The database's own error code, whatever the driver calls it.

        Drivers disagree on the attribute name, and getting it wrong fails
        silently -- the lookup returns None and every code-based branch is
        skipped, leaving whatever message-matching fallback exists to carry
        the logic on its own. That is exactly what happened here: this code
        read `pgcode`, which is *psycopg 2*'s name for it, while the project
        runs psycopg 3, where it is `sqlstate`. The PostgreSQL timeout check
        never once matched on a code, and timeouts were being identified
        solely by finding the English words "statement timeout" in the
        message -- so a server with a non-English lc_messages would have
        reported every timeout as "the database may be unavailable".

        Both names are tried, plus MySQL/pymysql's convention of putting the
        errno first in `args`. Returns None when nothing is found, which
        callers must treat as "no opinion" rather than "no match".
        """
        orig = getattr(exc, "orig", None)
        if orig is None:
            return None

        # The isinstance guard is not ceremony: an attribute that merely
        # *exists* is not a code. Anything present but not a string or int
        # is treated as absent so the next lookup still gets its turn --
        # otherwise one driver exposing an unrelated `sqlstate` attribute
        # would shadow the errno that actually identifies the error.
        for attribute in ("sqlstate", "pgcode"):
            code = getattr(orig, attribute, None)
            if isinstance(code, str | int):
                return code

        args = getattr(orig, "args", None)
        if args and isinstance(args[0], int):
            return args[0]

        return None
