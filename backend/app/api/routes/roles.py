from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_rbac_service, get_table_access_service, require_permission
from app.models.user import User
from app.schemas.role import RoleCreate, RoleRead, RoleUpdate, TableAccess
from app.services.exceptions import (
    DatabaseConnectionNotFoundError,
    PermissionNotFoundError,
    RoleAlreadyExistsError,
    RoleNotFoundError,
    SystemRoleImmutableError,
    TableNotFoundError,
)
from app.services.rbac_service import RBACService
from app.services.table_access_service import TableAccessService

router = APIRouter(prefix="/roles", tags=["roles"])


@router.get("", response_model=list[RoleRead])
def list_roles(
    rbac_service: RBACService = Depends(get_rbac_service),
    _: User = Depends(require_permission("roles:read")),
) -> list:
    return rbac_service.list_roles()


@router.post("", response_model=RoleRead, status_code=status.HTTP_201_CREATED)
def create_role(
    data: RoleCreate,
    rbac_service: RBACService = Depends(get_rbac_service),
    _: User = Depends(require_permission("roles:write")),
):
    try:
        return rbac_service.create_role(
            name=data.name,
            description=data.description,
            permission_codes=data.permission_codes,
        )
    except RoleAlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except PermissionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/{role_id}", response_model=RoleRead)
def get_role(
    role_id: UUID,
    rbac_service: RBACService = Depends(get_rbac_service),
    _: User = Depends(require_permission("roles:read")),
):
    try:
        return rbac_service.get_role(role_id)
    except RoleNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.patch("/{role_id}", response_model=RoleRead)
def update_role(
    role_id: UUID,
    data: RoleUpdate,
    rbac_service: RBACService = Depends(get_rbac_service),
    _: User = Depends(require_permission("roles:write")),
):
    try:
        return rbac_service.update_role(
            role_id,
            description=data.description,
            permission_codes=data.permission_codes,
        )
    except RoleNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/{role_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_role(
    role_id: UUID,
    rbac_service: RBACService = Depends(get_rbac_service),
    _: User = Depends(require_permission("roles:write")),
) -> None:
    try:
        rbac_service.delete_role(role_id)
    except RoleNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SystemRoleImmutableError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("/{role_id}/table-access/{connection_id}", response_model=TableAccess)
def get_table_access(
    role_id: UUID,
    connection_id: UUID,
    service: TableAccessService = Depends(get_table_access_service),
    _: User = Depends(require_permission("roles:read")),
):
    try:
        return service.get_access(role_id, connection_id)
    except (RoleNotFoundError, DatabaseConnectionNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.put(
    "/{role_id}/table-access/{connection_id}",
    response_model=TableAccess,
    description="Replaces the full list of tables this role may use on this connection.",
)
def set_table_access(
    role_id: UUID,
    connection_id: UUID,
    data: TableAccess,
    service: TableAccessService = Depends(get_table_access_service),
    _: User = Depends(require_permission("roles:write")),
):
    try:
        return service.set_access(role_id, connection_id, data)
    except (RoleNotFoundError, DatabaseConnectionNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except TableNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
