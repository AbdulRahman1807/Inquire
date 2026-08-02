from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_database_connection_service, require_permission
from app.models.user import User
from app.schemas.database_connection import (
    ConnectionTestResponse,
    DatabaseConnectionCreate,
    DatabaseConnectionRead,
    DatabaseConnectionUpdate,
)
from app.services.database_connection_service import DatabaseConnectionService
from app.services.exceptions import (
    DatabaseConnectionAccessDeniedError,
    DatabaseConnectionAlreadyExistsError,
    DatabaseConnectionNotFoundError,
    UnsupportedDialectError,
)

router = APIRouter(prefix="/connections", tags=["connections"])


@router.post("", response_model=DatabaseConnectionRead, status_code=status.HTTP_201_CREATED)
def create_connection(
    data: DatabaseConnectionCreate,
    service: DatabaseConnectionService = Depends(get_database_connection_service),
    current_user: User = Depends(require_permission("connections:write")),
):
    try:
        return service.create_connection(data, owner=current_user)
    except DatabaseConnectionAlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("", response_model=list[DatabaseConnectionRead])
def list_connections(
    service: DatabaseConnectionService = Depends(get_database_connection_service),
    current_user: User = Depends(require_permission("connections:read")),
) -> list:
    return service.list_connections(current_user=current_user)


@router.get("/{connection_id}", response_model=DatabaseConnectionRead)
def get_connection(
    connection_id: UUID,
    service: DatabaseConnectionService = Depends(get_database_connection_service),
    current_user: User = Depends(require_permission("connections:read")),
):
    try:
        return service.get_connection(connection_id, current_user=current_user)
    except DatabaseConnectionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DatabaseConnectionAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.patch("/{connection_id}", response_model=DatabaseConnectionRead)
def update_connection(
    connection_id: UUID,
    data: DatabaseConnectionUpdate,
    service: DatabaseConnectionService = Depends(get_database_connection_service),
    current_user: User = Depends(require_permission("connections:write")),
):
    try:
        return service.update_connection(connection_id, data, current_user=current_user)
    except DatabaseConnectionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DatabaseConnectionAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except DatabaseConnectionAlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.delete("/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_connection(
    connection_id: UUID,
    service: DatabaseConnectionService = Depends(get_database_connection_service),
    current_user: User = Depends(require_permission("connections:write")),
) -> None:
    try:
        service.delete_connection(connection_id, current_user=current_user)
    except DatabaseConnectionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DatabaseConnectionAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.post("/{connection_id}/test", response_model=ConnectionTestResponse)
def test_connection(
    connection_id: UUID,
    service: DatabaseConnectionService = Depends(get_database_connection_service),
    current_user: User = Depends(require_permission("connections:test")),
):
    try:
        return service.test_connection(connection_id, current_user=current_user)
    except DatabaseConnectionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DatabaseConnectionAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except UnsupportedDialectError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
