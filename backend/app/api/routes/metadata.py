from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_metadata_service, get_schema_note_service, require_permission
from app.models.user import User
from app.schemas.schema_note import SchemaNoteData, SchemaNotesRead
from app.schemas.schema_snapshot import DatabaseForeignKeyRead, DatabaseTableRead, SchemaSnapshotRead
from app.services.exceptions import (
    DatabaseConnectionAccessDeniedError,
    DatabaseConnectionNotFoundError,
    DatabaseUnreachableError,
    SchemaSnapshotNotFoundError,
    TableNotFoundError,
    UnsupportedDialectError,
)
from app.services.metadata_service import MetadataService
from app.services.schema_note_service import SchemaNoteService

router = APIRouter(prefix="/connections", tags=["metadata"])


@router.post("/{connection_id}/refresh", response_model=SchemaSnapshotRead)
def refresh_schema(
    connection_id: UUID,
    service: MetadataService = Depends(get_metadata_service),
    current_user: User = Depends(require_permission("connections:refresh")),
):
    try:
        return service.refresh_snapshot(connection_id, current_user=current_user)
    except DatabaseConnectionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DatabaseConnectionAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except UnsupportedDialectError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    # 502, not 500: refreshing means going out to the customer's own
    # database, and that database being down is an upstream failure. A 500
    # would claim the fault was this service's and send someone reading our
    # logs instead of checking their server.
    except DatabaseUnreachableError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get("/{connection_id}/schema", response_model=SchemaSnapshotRead)
def get_schema(
    connection_id: UUID,
    service: MetadataService = Depends(get_metadata_service),
    current_user: User = Depends(require_permission("connections:read")),
):
    try:
        return service.get_latest_snapshot(connection_id, current_user=current_user)
    except DatabaseConnectionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DatabaseConnectionAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except SchemaSnapshotNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/{connection_id}/tables", response_model=list[DatabaseTableRead])
def get_tables(
    connection_id: UUID,
    search: str | None = None,
    service: MetadataService = Depends(get_metadata_service),
    current_user: User = Depends(require_permission("connections:read")),
) -> list:
    try:
        return service.get_tables(connection_id, current_user=current_user, search=search)
    except DatabaseConnectionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DatabaseConnectionAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except SchemaSnapshotNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/{connection_id}/relationships", response_model=list[DatabaseForeignKeyRead])
def get_relationships(
    connection_id: UUID,
    service: MetadataService = Depends(get_metadata_service),
    current_user: User = Depends(require_permission("connections:read")),
) -> list:
    try:
        return service.get_relationships(connection_id, current_user=current_user)
    except DatabaseConnectionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DatabaseConnectionAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except SchemaSnapshotNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/{connection_id}/notes", response_model=SchemaNotesRead)
def get_notes(
    connection_id: UUID,
    service: SchemaNoteService = Depends(get_schema_note_service),
    current_user: User = Depends(require_permission("connections:read")),
):
    try:
        return service.list_notes(connection_id, current_user=current_user)
    except DatabaseConnectionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.put("/{connection_id}/notes", status_code=status.HTTP_204_NO_CONTENT)
def save_note(
    connection_id: UUID,
    data: SchemaNoteData,
    service: SchemaNoteService = Depends(get_schema_note_service),
    current_user: User = Depends(require_permission("connections:write")),
) -> None:
    """Add or replace one note. An empty note removes it."""
    try:
        service.save_note(connection_id, data, current_user=current_user)
    except (DatabaseConnectionNotFoundError, SchemaSnapshotNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DatabaseConnectionAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except TableNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
