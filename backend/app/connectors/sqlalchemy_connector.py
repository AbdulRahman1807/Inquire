import time

import sqlglot
from sqlalchemy import URL, Enum, create_engine, inspect, text
from sqlalchemy.engine import Engine, Inspector
from sqlalchemy.exc import SQLAlchemyError
from sqlglot import exp
from sqlglot.errors import SqlglotError

from app.connectors.base import (
    BaseConnector,
    ColumnMetadata,
    ConnectionTestResult,
    DatabaseMetadata,
    ForeignKeyMetadata,
    IndexMetadata,
    SchemaMetadata,
    TableMetadata,
)
from app.runtime.dialects import get_dialect

#: Length of database_columns.type, where the text built below is stored.
_MAX_TYPE_LENGTH = 255


def _unwrap(node: exp.Expression) -> exp.Expression:
    """Strip the casts, brackets and charset markers databases add to a CHECK."""
    while isinstance(node, (exp.Cast, exp.Paren, exp.Introducer)):
        node = node.expression if isinstance(node, exp.Introducer) else node.this
    return node


def allowed_values(check: str, parser: str) -> tuple[str, list[str]] | None:
    """
    The column and its values, if *check* is exactly "column IN (strings)".

    Anything else returns None. A rule only partly understood would tell the
    model that a value which does exist isn't there.
    """
    try:
        rule = _unwrap(sqlglot.parse_one(check, dialect=parser))
    except SqlglotError:
        return None

    if isinstance(rule, exp.In):
        options = rule.expressions
    elif isinstance(rule, exp.EQ) and isinstance(rule.expression, exp.Any):
        # PostgreSQL stores IN (...) as = ANY (ARRAY[...]).
        options = _unwrap(rule.expression.this).expressions
    else:
        return None

    column = _unwrap(rule.this)
    values = [_unwrap(option) for option in options]
    if not isinstance(column, exp.Column) or not values:
        return None
    if not all(isinstance(value, exp.Literal) and value.is_string for value in values):
        return None
    return column.name, [value.this for value in values]


def _type_text(column_type, values: list[str] | None) -> str:
    """
    The column's type, followed by the only values it can hold, if known.

    This is what the model reads. Without the values it has to guess how they
    are spelled, and a wrong guess returns no rows rather than an error.
    """
    if not values and isinstance(column_type, Enum):
        values = column_type.enums
    if not values:
        return str(column_type)

    listed = ", ".join("'" + value.replace("'", "''") + "'" for value in values)
    described = f"{column_type} IN ({listed})"
    return described if len(described) <= _MAX_TYPE_LENGTH else str(column_type)


class SQLAlchemyConnector(BaseConnector):
    """
    Generic connector built entirely on SQLAlchemy's engine + Inspector.

    Subclasses set only `driver` (a SQLAlchemy dialect+DBAPI string, e.g.
    "postgresql+psycopg"). Connection testing, dialect/version detection,
    and schema inspection are all handled here via SQLAlchemy's own dialect
    system rather than dialect-specific SQL -- adding a new database means
    adding a subclass with a driver string, not reimplementing this logic.
    """

    driver: str = ""

    #: sqlglot's name for this database, for reading its CHECK rules. None
    #: where they aren't read.
    check_parser: str | None = None

    def _build_url(self) -> URL:
        return URL.create(
            drivername=self.driver,
            username=self.params.username,
            password=self.params.password,
            host=self.params.host,
            port=self.params.port,
            database=self.params.database,
            query=self._connect_query_args(),
        )

    def _connect_query_args(self) -> dict[str, str]:
        """SSL query args to append to the connection URL. Subclasses whose
        dialect uses different key names/casing than libpq's `sslmode`
        should override this."""
        if self.params.ssl_mode:
            return {"sslmode": self.params.ssl_mode}
        return {}

    def _excluded_schemas(self) -> set[str]:
        """System/internal schemas not worth surfacing during discovery."""
        return set()

    def _schema_names_to_inspect(self, inspector: Inspector) -> list[str]:
        """
        Which schema names discover_schema() should walk.

        Default: every schema the Inspector reports, minus
        _excluded_schemas() -- correct for Postgres/MSSQL, where a
        "schema" is a namespace *within* the one database this connection
        is scoped to (e.g. "public"), so nothing outside that database is
        ever visible anyway. MySQL has no such boundary -- its "schemas"
        (per SQLAlchemy's dialect) ARE sibling databases on the same
        server, so the default would leak every other database the
        credentials can see. MySQLConnector overrides this to return only
        the one database this connection was actually configured for.
        """
        return [name for name in inspector.get_schema_names() if name not in self._excluded_schemas()]

    #: Seconds to allow for establishing a connection, as opposed to running
    #: a statement once connected (that bound is the executor's, and differs
    #: per database -- see app/runtime/dialects).
    connect_timeout_seconds: int = 5

    def _create_engine(self) -> Engine:
        # The keyword differs per driver and an unrecognised one is a hard
        # connect failure rather than a warning: psycopg and pymysql take
        # `connect_timeout`, pyodbc takes `timeout`. Hardcoding libpq's
        # spelling here meant SQL Server connections could not be opened at
        # all. The dialect owns that difference.
        #
        # `driver` is a SQLAlchemy "dialect+dbapi" string ("mssql+pyodbc"),
        # and the dialect registry is keyed on the dialect half of it.
        dialect = get_dialect(self.driver.split("+")[0])
        return create_engine(
            self._build_url(),
            pool_pre_ping=True,
            connect_args=dialect.connect_args(
                connect_timeout_seconds=self.connect_timeout_seconds
            ),
        )

    def test_connection(self) -> ConnectionTestResult:
        start = time.monotonic()
        engine = self._create_engine()

        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
                dialect = conn.dialect
                version_info = getattr(dialect, "server_version_info", None)
                server_version = (
                    ".".join(str(part) for part in version_info) if version_info else None
                )

            return ConnectionTestResult(
                success=True,
                message="Connection successful",
                dialect=dialect.name,
                driver=dialect.driver,
                server_version=server_version,
                latency_ms=round((time.monotonic() - start) * 1000, 2),
            )
        except SQLAlchemyError as exc:
            return ConnectionTestResult(success=False, message=str(exc.__cause__ or exc))
        finally:
            engine.dispose()

    def discover_schema(self) -> DatabaseMetadata:
        engine = self._create_engine()

        try:
            inspector = inspect(engine)
            schemas = []

            for schema_name in self._schema_names_to_inspect(inspector):
                tables = [
                    self._inspect_table(inspector, table_name, schema_name)
                    for table_name in inspector.get_table_names(schema=schema_name)
                ]
                views = self._view_names(inspector, schema_name)
                readable = (self._inspect_view(inspector, name, schema_name) for name in views)
                tables += [view for view in readable if view.columns]

                schemas.append(SchemaMetadata(name=schema_name, tables=tables, views=views))

            return DatabaseMetadata(schemas=schemas)
        finally:
            engine.dispose()

    def _view_names(self, inspector: Inspector, schema_name: str) -> list[str]:
        names = inspector.get_view_names(schema=schema_name)
        try:
            return [*names, *inspector.get_materialized_view_names(schema=schema_name)]
        except NotImplementedError:
            return names  # This database has no materialized views.

    def _inspect_view(
        self, inspector: Inspector, view_name: str, schema_name: str
    ) -> TableMetadata:
        try:
            columns = inspector.get_columns(view_name, schema=schema_name)
        except SQLAlchemyError:
            # MySQL keeps a view whose table was dropped, but can't describe
            # it. One of those must not stop the rest from being read.
            columns = []
        return TableMetadata(
            name=view_name,
            columns=[
                ColumnMetadata(
                    name=col["name"],
                    type=_type_text(col["type"], None),
                    nullable=col["nullable"],
                )
                for col in columns
            ],
        )

    def _allowed_values(
        self, inspector: Inspector, table_name: str, schema_name: str
    ) -> dict[str, list[str]]:
        if self.check_parser is None:
            return {}
        checks = inspector.get_check_constraints(table_name, schema=schema_name)
        found = (allowed_values(check["sqltext"], self.check_parser) for check in checks)
        return dict(rule for rule in found if rule is not None)

    def _inspect_table(self, inspector: Inspector, table_name: str, schema_name: str) -> TableMetadata:
        values_by_column = self._allowed_values(inspector, table_name, schema_name)
        columns = [
            ColumnMetadata(
                name=col["name"],
                type=_type_text(col["type"], values_by_column.get(col["name"])),
                nullable=col["nullable"],
                default=str(col["default"]) if col.get("default") is not None else None,
            )
            for col in inspector.get_columns(table_name, schema=schema_name)
        ]

        primary_key = inspector.get_pk_constraint(table_name, schema=schema_name).get(
            "constrained_columns", []
        ) or []

        foreign_keys = [
            ForeignKeyMetadata(
                constrained_columns=fk["constrained_columns"],
                referred_table=fk["referred_table"],
                referred_columns=fk["referred_columns"],
                referred_schema=fk.get("referred_schema"),
            )
            for fk in inspector.get_foreign_keys(table_name, schema=schema_name)
        ]

        indexes = [
            IndexMetadata(
                columns=idx.get("column_names", []) or [],
                unique=idx.get("unique", False),
                name=idx.get("name"),
            )
            for idx in inspector.get_indexes(table_name, schema=schema_name)
        ]

        return TableMetadata(
            name=table_name,
            columns=columns,
            primary_key=primary_key,
            foreign_keys=foreign_keys,
            indexes=indexes,
        )
