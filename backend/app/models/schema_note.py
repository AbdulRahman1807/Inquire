from uuid import UUID

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models import ORMBase


class SchemaNote(ORMBase):
    """
    What an administrator wrote about one table, one column, or one business
    term on a connection.

    The fields that don't apply are empty strings, not NULLs, because the
    unique constraint would treat two NULL rows as different. Tables are named
    rather than linked to a snapshot, so a note outlives a schema refresh.
    """

    __tablename__ = "schema_notes"
    __table_args__ = (
        UniqueConstraint(
            "connection_id",
            "schema_name",
            "table_name",
            "column_name",
            "term",
            name="uq_schema_notes_connection_subject",
        ),
    )

    connection_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("database_connections.id", ondelete="CASCADE"),
        nullable=False,
    )
    schema_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    table_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    column_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    term: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    note: Mapped[str] = mapped_column(Text, nullable=False)
