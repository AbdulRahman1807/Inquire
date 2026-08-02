"""
app/schemas/audit_log.py

Read-only schema for the audit trail. There is no create/update/delete API
for audit logs -- rows are written internally by AuditService as a side
effect of the chat/execution pipeline (see app/services/audit_service.py),
never directly by a client.
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    event_type: str
    actor_id: UUID | None
    resource_id: UUID | None
    event_metadata: dict
    created_at: datetime


class AuditLogListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[AuditLogRead]
