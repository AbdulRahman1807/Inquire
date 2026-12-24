from app.connectors.sqlalchemy_connector import SQLAlchemyConnector


class PostgresConnector(SQLAlchemyConnector):
    driver = "postgresql+psycopg"
    check_parser = "postgres"

    def _excluded_schemas(self) -> set[str]:
        return {"information_schema", "pg_catalog", "pg_toast"}
