from sqlalchemy.engine import Inspector

from app.connectors.sqlalchemy_connector import SQLAlchemyConnector


class MySQLConnector(SQLAlchemyConnector):
    """
    Uses SQLAlchemy's mysql+pymysql dialect. Requires the `pymysql` driver
    package (not installed by default) -- add it to requirements.txt when
    MySQL support is actually exercised.
    """

    driver = "mysql+pymysql"
    check_parser = "mysql"

    def _connect_query_args(self) -> dict[str, str]:
        # MySQL's SSL query arg name/casing differs from libpq's `sslmode`.
        if self.params.ssl_mode:
            return {"ssl_mode": self.params.ssl_mode.upper()}
        return {}

    def _schema_names_to_inspect(self, inspector: Inspector) -> list[str]:
        # MySQL has no schema/database distinction -- SQLAlchemy's
        # get_schema_names() returns every database on the server the
        # credentials can see, not just the one this connection is
        # configured for. Restrict discovery to that one database only,
        # instead of leaking every sibling database on the same server.
        return [self.params.database]
