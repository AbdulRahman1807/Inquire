"""
Resolves a stored DatabaseDialect to the connector that can talk to it.

The set of databases here is not maintained independently. It is checked
against app/runtime/dialects at import time, because the two lists answering
differently is a specific and nasty bug: a dialect the connector layer
accepts but the execution layer does not would let a user create a
connection, refresh its schema and generate SQL against it, only to fail at
the moment they try to run something.
"""

from app.connectors.base import BaseConnector, ConnectionParams
from app.connectors.mssql import MSSQLConnector
from app.connectors.mysql import MySQLConnector
from app.connectors.oracle import OracleConnector
from app.connectors.postgres import PostgresConnector
from app.models.database_connection import DatabaseDialect
from app.runtime.dialects import SUPPORTED
from app.runtime.exceptions import UnsupportedDialectError

_CONNECTOR_CLASSES: dict[DatabaseDialect, type[BaseConnector]] = {
    DatabaseDialect.POSTGRESQL: PostgresConnector,
    DatabaseDialect.MYSQL: MySQLConnector,
    DatabaseDialect.MSSQL: MSSQLConnector,
    DatabaseDialect.ORACLE: OracleConnector,
}

# A dialect the runtime can execute against but nothing can connect to, or
# the reverse, is drift that would otherwise surface as a confusing failure
# much later in a user's session. Fail at import instead.
_missing_connector = SUPPORTED - _CONNECTOR_CLASSES.keys()
_missing_dialect = _CONNECTOR_CLASSES.keys() - SUPPORTED
if _missing_connector or _missing_dialect:  # pragma: no cover - import-time guard
    raise RuntimeError(
        "Connector registry and runtime dialect registry disagree. "
        f"Execution dialect but no connector: {sorted(d.value for d in _missing_connector)}; "
        f"connector but no execution dialect: {sorted(d.value for d in _missing_dialect)}."
    )


def get_connector(dialect: DatabaseDialect, params: ConnectionParams) -> BaseConnector:
    connector_class = _CONNECTOR_CLASSES.get(dialect)
    if connector_class is None:
        raise UnsupportedDialectError(f"'{dialect.value}' is not a supported database.")
    return connector_class(params)
