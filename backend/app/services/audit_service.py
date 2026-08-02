"""
app/services/audit_service.py

Records events into the cross-cutting audit trail (app.models.audit_log).

This is the concrete implementation of the interface that
ExecutionService's audit hook (and the chat/confirm orchestration flow)
were built against from the start -- no more logger.info() stub.
"""

from uuid import UUID

from app.models.audit_log import AuditLog
from app.repositories.audit_log_repository import AuditLogRepository


class AuditService:
    """Writes AuditLog rows. Stateless aside from its repository."""

    def __init__(self, repository: AuditLogRepository) -> None:
        self.repository = repository

    def record_event(
        self,
        *,
        event_type: str,
        actor_id: UUID | None,
        resource_id: UUID | None,
        metadata: dict,
    ) -> AuditLog:
        log = AuditLog(
            event_type=event_type,
            actor_id=actor_id,
            resource_id=resource_id,
            event_metadata=metadata,
        )
        return self.repository.create(log)

    def list_events(self, *, limit: int = 50, offset: int = 0) -> tuple[list[AuditLog], int]:
        return self.repository.list_all(limit=limit, offset=offset)
