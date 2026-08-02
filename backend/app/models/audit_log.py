"""
app/models/audit_log.py

ORM model for the cross-cutting audit trail.

Every meaningful step of the chat -> generate -> validate -> execute
pipeline writes one row here (see app.services.audit_service.AuditService).
Unlike QueryExecution (which only covers the execution step of the SQL
Runtime), this table covers the *entire* pipeline across both the AI Query
Engine and the Runtime.
"""

from uuid import UUID

from sqlalchemy import String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import ForeignKey

from app.db.models import ORMBase


class AuditLog(ORMBase):
    """
    A single recorded event in the pipeline.

    `resource_id` deliberately has no foreign key -- it points at whichever
    resource is relevant to `event_type` (a connection, a conversation, a
    message, an execution record, ...), so it can't be constrained to one
    table. Append-only: rows are never updated or deleted by application
    logic.
    """

    __tablename__ = "audit_logs"

    event_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)

    actor_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    resource_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        nullable=True,
        index=True,
    )

    # Named `event_metadata`, not `metadata` -- SQLAlchemy's declarative Base
    # reserves the `metadata` attribute name for its own MetaData instance.
    event_metadata: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
