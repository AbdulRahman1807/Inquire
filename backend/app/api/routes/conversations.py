from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_conversation_service, require_permission
from app.models.user import User
from app.schemas.conversation import ConversationDetailRead, ConversationRead
from app.services.conversation_service import ConversationService
from app.services.exceptions import ConversationAccessDeniedError, ConversationNotFoundError

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationRead])
def list_conversations(
    service: ConversationService = Depends(get_conversation_service),
    current_user: User = Depends(require_permission("conversations:read")),
) -> list:
    return service.list_conversations(current_user=current_user)


@router.get("/{conversation_id}", response_model=ConversationDetailRead)
def get_conversation(
    conversation_id: UUID,
    service: ConversationService = Depends(get_conversation_service),
    current_user: User = Depends(require_permission("conversations:read")),
):
    try:
        return service.get_conversation(conversation_id, current_user=current_user)
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ConversationAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: UUID,
    service: ConversationService = Depends(get_conversation_service),
    current_user: User = Depends(require_permission("conversations:write")),
) -> None:
    try:
        service.delete_conversation(conversation_id, current_user=current_user)
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ConversationAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
