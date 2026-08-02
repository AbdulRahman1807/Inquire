from app.connectors.base import BaseConnector, ConnectionParams
from app.connectors.mssql import MSSQLConnector
from app.connectors.mysql import MySQLConnector
from app.connectors.postgres import PostgresConnector
from app.models.database_connection import DatabaseDialect

_CONNECTOR_CLASSES: dict[DatabaseDialect, type[BaseConnector]] = {
    DatabaseDialect.POSTGRESQL: PostgresConnector,
    DatabaseDialect.MYSQL: MySQLConnector,
    DatabaseDialect.MSSQL: MSSQLConnector,
    # DatabaseDialect.ORACLE: not yet implemented -- add an OracleConnector
    # subclass (driver="oracle+oracledb") plus the oracledb package when needed.
}


def get_connector(dialect: DatabaseDialect, params: ConnectionParams) -> BaseConnector:
    connector_class = _CONNECTOR_CLASSES.get(dialect)
    if connector_class is None:
        raise NotImplementedError(f"No connector implemented yet for dialect '{dialect.value}'")
    return connector_class(params)
