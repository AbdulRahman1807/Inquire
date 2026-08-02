from app.connectors.sqlalchemy_connector import SQLAlchemyConnector


class MSSQLConnector(SQLAlchemyConnector):
    """
    Uses SQLAlchemy's mssql+pyodbc dialect. Requires the `pyodbc` driver
    package plus a configured ODBC driver on the host (not installed by
    default) -- add these when SQL Server support is actually exercised.
    """

    driver = "mssql+pyodbc"

    def _excluded_schemas(self) -> set[str]:
        return {"sys", "INFORMATION_SCHEMA"}
