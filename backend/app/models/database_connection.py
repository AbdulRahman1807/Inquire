import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models import ORMBase


class DatabaseDialect(str, enum.Enum):
    POSTGRESQL = "postgresql"
    MYSQL = "mysql"
    MSSQL = "mssql"
    ORACLE = "oracle"


class ConnectionStatus(str, enum.Enum):
    UNTESTED = "untested"
    CONNECTED = "connected"
    FAILED = "failed"


class DatabaseConnection(ORMBase):
    """
    A stored credential set for an external, customer-owned database.

    The platform never copies business data from these connections -- only
    connectivity metadata and (later) structural schema snapshots live here.
    `encrypted_password` is Fernet-encrypted at rest and must never appear in
    any API response.
    """

    __tablename__ = "database_connections"

    name: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)

    dialect: Mapped[DatabaseDialect] = mapped_column(
        Enum(
            DatabaseDialect,
            name="database_dialect",
            native_enum=True,
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
    )

    host: Mapped[str] = mapped_column(String(255), nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False)
    database: Mapped[str] = mapped_column(String(255), nullable=False)
    username: Mapped[str] = mapped_column(String(255), nullable=False)

    encrypted_password: Mapped[str] = mapped_column(String, nullable=False)

    ssl_mode: Mapped[str | None] = mapped_column(String(50), nullable=True)

    status: Mapped[ConnectionStatus] = mapped_column(
        Enum(
            ConnectionStatus,
            name="connection_status",
            native_enum=True,
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        default=ConnectionStatus.UNTESTED,
        server_default=ConnectionStatus.UNTESTED.value,
        nullable=False,
    )

    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(1000), nullable=True)

    owner_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
