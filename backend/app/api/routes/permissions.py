from fastapi import APIRouter, Depends

from app.api.deps import get_rbac_service, require_permission
from app.models.user import User
from app.schemas.permission import PermissionRead
from app.services.rbac_service import RBACService

router = APIRouter(prefix="/permissions", tags=["permissions"])


@router.get("", response_model=list[PermissionRead])
def list_permissions(
    rbac_service: RBACService = Depends(get_rbac_service),
    _: User = Depends(require_permission("permissions:read")),
) -> list:
    return rbac_service.list_permissions()
