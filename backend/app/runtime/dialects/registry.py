"""
The list of databases this system supports, and the single place that
decides what "supported" means.

Support is a claim about verification, not about availability. SQLAlchemy
can drive roughly twenty databases; that gets you a connection, not a
guarantee about what happens when a query runs too long or a preview needs
to roll back. Every entry below is a database someone wrote a dialect for
and stated its capabilities deliberately -- so the list is short on purpose
and grows by doing the work, not by adding a name.

An unrecognised database is refused rather than approximated. That is a
reversal of an earlier design here, which fell back to a generic
least-common-denominator implementation so that anything would at least
connect. The problem with that is what a successful connection communicates:
downstream, and to the user, it reads as a database this system stands
behind. The original failure being corrected was precisely a database that
looked supported while silently having no runaway-query control -- so
"connects but guarantees nothing" recreates the bug in a politer form.

This registry is also the source of truth for app/connectors/registry.py,
so the set of databases you can *store a connection for* and the set the
runtime can *execute against* cannot drift apart.
"""

from app.models.database_connection import DatabaseDialect
from app.runtime.dialects.base import ExecutionDialect
from app.runtime.dialects.mssql import MSSQLDialect
from app.runtime.dialects.mysql import MySQLDialect
from app.runtime.dialects.oracle import OracleDialect
from app.runtime.dialects.postgres import PostgresDialect
from app.runtime.exceptions import UnsupportedDialectError

#: Instances, not classes: dialects are stateless and thread-safe, so one
#: each is shared for the process lifetime.
#:
#: Keyed on SQLAlchemy's own `engine.dialect.name`, which is what an Engine
#: reports at runtime and therefore what the executor has in hand.
_DIALECTS: dict[str, ExecutionDialect] = {
    d.name: d
    for d in (
        PostgresDialect(),
        MySQLDialect(),
        MSSQLDialect(),
        OracleDialect(),
    )
}

#: The same set expressed as the stored enum, so the connector layer and the
#: execution layer are guaranteed to agree. A DatabaseDialect value with no
#: ExecutionDialect behind it would be storable but not runnable.
SUPPORTED: frozenset[DatabaseDialect] = frozenset(
    dialect for dialect in DatabaseDialect if dialect.value in _DIALECTS
)


def get_dialect(name: str | None) -> ExecutionDialect:
    """
    Return the ExecutionDialect for SQLAlchemy dialect *name*.

    Raises UnsupportedDialectError for anything not in the list above --
    deliberately, rather than approximating. See the module docstring.
    """
    if not name or name not in _DIALECTS:
        supported = ", ".join(sorted(_DIALECTS))
        raise UnsupportedDialectError(
            f"'{name or 'unknown'}' is not a supported database. Supported: {supported}."
        )
    return _DIALECTS[name]


def for_engine(engine) -> ExecutionDialect:
    """Convenience wrapper: the dialect for an already-built Engine."""
    return get_dialect(getattr(engine.dialect, "name", None))
