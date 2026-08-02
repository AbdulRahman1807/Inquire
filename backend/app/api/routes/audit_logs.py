from fastapi import APIRouter, Depends

from app.api.deps import get_audit_service, require_permission
from app.models.user import User
from app.schemas.audit_log import AuditLogListResponse
from app.services.audit_service import AuditService

router = APIRouter(prefix="/audit-logs", tags=["audit-logs"])


@router.get("", response_model=AuditLogListResponse)
def list_audit_logs(
    limit: int = 50,
    offset: int = 0,
    service: AuditService = Depends(get_audit_service),
    _: User = Depends(require_permission("audit:read")),
) -> AuditLogListResponse:
    items, total = service.list_events(limit=min(limit, 200), offset=offset)
    return AuditLogListResponse(total=total, limit=limit, offset=offset, items=items)
