from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models import ORMBase

# Note: these classes are named Database* (DatabaseForeignKey, DatabaseIndex,
# DatabaseView) rather than bare ForeignKey/Index/View to avoid shadowing
# SQLAlchemy's own `ForeignKey` (used throughout this file) and to keep
# naming consistent with DatabaseSchema/DatabaseTable/DatabaseColumn.


class SchemaSnapshot(ORMBase):
    """
    An immutable, versioned capture of a DatabaseConnection's structure.

    Snapshots are never overwritten -- MetadataService either creates a new
    version or, if the computed schema_hash is unchanged since the latest
    version, reuses it as a no-op. "Latest" is simply the highest `version`
    for a given connection_id.
    """

    __tablename__ = "schema_snapshots"
    __table_args__ = (
        UniqueConstraint("connection_id", "version", name="uq_schema_snapshots_connection_version"),
    )

    connection_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("database_connections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    schemas: Mapped[list["DatabaseSchema"]] = relationship(
        back_populates="snapshot",
        cascade="all, delete-orphan",
        order_by="DatabaseSchema.name",
        lazy="selectin",
    )


class DatabaseSchema(ORMBase):
    __tablename__ = "database_schemas"

    snapshot_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("schema_snapshots.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)

    snapshot: Mapped[SchemaSnapshot] = relationship(back_populates="schemas")
    tables: Mapped[list["DatabaseTable"]] = relationship(
        back_populates="db_schema",
        cascade="all, delete-orphan",
        order_by="DatabaseTable.name",
        lazy="selectin",
    )
    views: Mapped[list["DatabaseView"]] = relationship(
        back_populates="db_schema",
        cascade="all, delete-orphan",
        order_by="DatabaseView.name",
        lazy="selectin",
    )


class DatabaseTable(ORMBase):
    __tablename__ = "database_tables"

    schema_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("database_schemas.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)

    db_schema: Mapped[DatabaseSchema] = relationship(back_populates="tables")
    columns: Mapped[list["DatabaseColumn"]] = relationship(
        back_populates="table",
        cascade="all, delete-orphan",
        order_by="DatabaseColumn.name",
        lazy="selectin",
    )
    foreign_keys: Mapped[list["DatabaseForeignKey"]] = relationship(
        back_populates="table", cascade="all, delete-orphan", lazy="selectin"
    )
    indexes: Mapped[list["DatabaseIndex"]] = relationship(
        back_populates="table", cascade="all, delete-orphan", lazy="selectin"
    )

    @property
    def schema_name(self) -> str:
        return self.db_schema.name


class DatabaseColumn(ORMBase):
    __tablename__ = "database_columns"

    table_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("database_tables.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[str] = mapped_column(String(255), nullable=False)
    nullable: Mapped[bool] = mapped_column(Boolean, nullable=False)
    default: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    is_primary_key: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    table: Mapped[DatabaseTable] = relationship(back_populates="columns")


class DatabaseForeignKey(ORMBase):
    __tablename__ = "database_foreign_keys"

    table_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("database_tables.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    constrained_columns: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    referred_schema: Mapped[str | None] = mapped_column(String(255), nullable=True)
    referred_table: Mapped[str] = mapped_column(String(255), nullable=False)
    referred_columns: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)

    table: Mapped[DatabaseTable] = relationship(back_populates="foreign_keys")

    @property
    def table_name(self) -> str:
        return self.table.name


class DatabaseIndex(ORMBase):
    __tablename__ = "database_indexes"

    table_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("database_tables.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    columns: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    unique: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    table: Mapped[DatabaseTable] = relationship(back_populates="indexes")


class DatabaseView(ORMBase):
    __tablename__ = "database_views"

    schema_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("database_schemas.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)

    db_schema: Mapped[DatabaseSchema] = relationship(back_populates="views")
