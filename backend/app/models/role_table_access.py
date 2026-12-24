from uuid import UUID

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models import ORMBase

#: Stored as both schema_name and table_name to mean "every table on this
#: connection, including ones added later". A marker rather than NULLs because
#: the unique constraint below would treat two NULL rows as different.
ALL_TABLES = "*"


class RoleTableAccess(ORMBase):
    """
    One table a role may use on one connection.

    No row means no access. What the role may do with the table (read, add,
    change, delete) is decided by its execution:* permissions, not here.
    """

    __tablename__ = "role_table_access"
    __table_args__ = (
        UniqueConstraint(
            "role_id",
            "connection_id",
            "schema_name",
            "table_name",
            name="uq_role_table_access_role_connection_table",
        ),
    )

    role_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("roles.id", ondelete="CASCADE"),
        nullable=False,
    )
    connection_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("database_connections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    schema_name: Mapped[str] = mapped_column(String(255), nullable=False)
    table_name: Mapped[str] = mapped_column(String(255), nullable=False)
