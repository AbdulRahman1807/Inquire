"""
Connector abstraction for talking to customer-owned databases.

BaseConnector defines the contract; SQLAlchemyConnector (in
sqlalchemy_connector.py) implements it once, generically, on top of
SQLAlchemy's own engine/Inspector/dialect system. Per-dialect subclasses
only supply a driver string -- see postgres.py / mysql.py / mssql.py.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ConnectionParams:
    host: str
    port: int
    database: str
    username: str
    password: str
    ssl_mode: str | None = None


@dataclass
class ConnectionTestResult:
    success: bool
    message: str
    dialect: str | None = None
    driver: str | None = None
    server_version: str | None = None
    latency_ms: float | None = None


@dataclass
class ColumnMetadata:
    name: str
    type: str
    nullable: bool
    default: str | None = None


@dataclass
class ForeignKeyMetadata:
    constrained_columns: list[str]
    referred_table: str
    referred_columns: list[str]
    referred_schema: str | None = None


@dataclass
class IndexMetadata:
    columns: list[str]
    unique: bool
    name: str | None = None


@dataclass
class TableMetadata:
    name: str
    columns: list[ColumnMetadata] = field(default_factory=list)
    primary_key: list[str] = field(default_factory=list)
    foreign_keys: list[ForeignKeyMetadata] = field(default_factory=list)
    indexes: list[IndexMetadata] = field(default_factory=list)


@dataclass
class SchemaMetadata:
    name: str
    tables: list[TableMetadata] = field(default_factory=list)
    #: Every view's name. Those whose columns could be read are in `tables` too.
    views: list[str] = field(default_factory=list)


@dataclass
class DatabaseMetadata:
    schemas: list[SchemaMetadata] = field(default_factory=list)


class BaseConnector(ABC):
    """Contract every supported dialect connector must fulfil."""

    def __init__(self, params: ConnectionParams) -> None:
        self.params = params

    @abstractmethod
    def test_connection(self) -> ConnectionTestResult: ...

    @abstractmethod
    def discover_schema(self) -> DatabaseMetadata: ...
