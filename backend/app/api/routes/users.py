from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_rbac_service, get_user_service, require_permission
from app.models.user import User
from app.schemas.user import UserRead
from app.services.exceptions import RoleNotFoundError, UserNotFoundError
from app.services.rbac_service import RBACService
from app.services.user_service import UserService

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserRead])
def list_users(
    skip: int = 0,
    limit: int = 100,
    user_service: UserService = Depends(get_user_service),
    _: User = Depends(require_permission("users:read")),
) -> list:
    return user_service.list_users(skip=skip, limit=limit)


@router.get("/{user_id}", response_model=UserRead)
def get_user(
    user_id: UUID,
    user_service: UserService = Depends(get_user_service),
    _: User = Depends(require_permission("users:read")),
):
    try:
        return user_service.get_user(user_id)
    except UserNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{user_id}/roles/{role_id}", response_model=UserRead)
def assign_role(
    user_id: UUID,
    role_id: UUID,
    rbac_service: RBACService = Depends(get_rbac_service),
    _: User = Depends(require_permission("roles:assign")),
):
    try:
        return rbac_service.assign_role_to_user(user_id=user_id, role_id=role_id)
    except (UserNotFoundError, RoleNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.delete("/{user_id}/roles/{role_id}", response_model=UserRead)
def revoke_role(
    user_id: UUID,
    role_id: UUID,
    rbac_service: RBACService = Depends(get_rbac_service),
    _: User = Depends(require_permission("roles:assign")),
):
    try:
        return rbac_service.revoke_role_from_user(user_id=user_id, role_id=role_id)
    except (UserNotFoundError, RoleNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
