from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import (
    get_context_service,
    get_database_connection_service,
    get_llm_service,
    get_orchestration_service,
    rate_limit_chat,
    require_permission,
)
from app.models.user import User
from app.runtime.exceptions import (
    ExecutionError,
    ExecutionTimeoutError,
    LockContentionError,
    InsufficientRuntimePermissionsError,
    SQLValidationError,
)
from app.schemas.chat import ChatRequest, ChatResponse
from app.schemas.llm_provider import LLMProviderCreate, LLMProviderRead, LLMProviderUpdate
from app.services.context_service import ContextService
from app.services.database_connection_service import DatabaseConnectionService
from app.services.exceptions import (
    GENERATION_FAILED_REPLY,
    ConversationAccessDeniedError,
    ConversationConnectionMismatchError,
    ConversationNotFoundError,
    DatabaseConnectionAccessDeniedError,
    DatabaseConnectionNotFoundError,
    LLMProviderAlreadyExistsError,
    LLMProviderNotFoundError,
    MessageAlreadyExecutedError,
    MessageHasNoGeneratedSQLError,
    MessageNotFoundError,
    NoActiveLLMProviderError,
    SchemaSnapshotNotFoundError,
    SQLGenerationFailedError,
    UnsupportedProviderTypeError,
)
from app.services.llm_service import LLMService
from app.services.orchestration_service import OrchestrationService

router = APIRouter(prefix="/ai", tags=["ai"])


def _to_chat_response(result) -> ChatResponse:
    return ChatResponse(
        conversation_id=result.conversation_id,
        message_id=result.message_id,
        sql=result.sql,
        explanation=result.explanation,
        sql_explanation=result.sql_explanation,
        provider=result.provider,
        status=result.status,
        statement_type=result.statement_type,
        execution=result.execution,
        preview=result.preview,
        repair_attempts=result.repair_attempts,
        original_sql=result.original_sql,
    )


@router.get("/starter-questions", response_model=list[str])
def starter_questions(
    connection_id: UUID,
    connection_service: DatabaseConnectionService = Depends(get_database_connection_service),
    context_service: ContextService = Depends(get_context_service),
    current_user: User = Depends(require_permission("ai:chat")),
):
    """Questions to suggest on an empty chat, from the tables the caller may use."""
    try:
        connection = connection_service.get_connection(connection_id, current_user=current_user)
    except DatabaseConnectionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return context_service.starter_questions(connection, current_user)


@router.post("/chat", response_model=ChatResponse, dependencies=[Depends(rate_limit_chat)])
def chat(
    data: ChatRequest,
    service: OrchestrationService = Depends(get_orchestration_service),
    current_user: User = Depends(require_permission("ai:chat")),
):
    try:
        result = service.run_query(
            connection_id=data.connection_id,
            message=data.message,
            conversation_id=data.conversation_id,
            current_user=current_user,
        )
    except (DatabaseConnectionNotFoundError, ConversationNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (DatabaseConnectionAccessDeniedError, ConversationAccessDeniedError) as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ConversationConnectionMismatchError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except SchemaSnapshotNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except NoActiveLLMProviderError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except UnsupportedProviderTypeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except SQLGenerationFailedError as exc:
        # The reason is in the audit log; it means nothing to the person asking.
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=GENERATION_FAILED_REPLY,
        ) from exc
    except SQLValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"message": "Generated SQL failed validation", "errors": exc.errors},
        ) from exc
    except InsufficientRuntimePermissionsError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    # The three below mirror /connections/{id}/execute. Reached when the
    # statement failed and self-correction either wasn't applicable or didn't
    # produce something that ran; the message carries the database's own
    # (sanitized) complaint.
    #
    # 409, not 400 or 500: the SQL was valid and the database is healthy;
    # another transaction simply held the rows. Retrying is the remedy,
    # which is what this status tells a client.
    except LockContentionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ExecutionTimeoutError as exc:
        raise HTTPException(status_code=status.HTTP_408_REQUEST_TIMEOUT, detail=str(exc)) from exc
    except ExecutionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return _to_chat_response(result)


@router.post("/chat/{message_id}/confirm", response_model=ChatResponse)
def confirm_chat(
    message_id: UUID,
    service: OrchestrationService = Depends(get_orchestration_service),
    current_user: User = Depends(require_permission("ai:chat")),
):
    try:
        result = service.confirm_query(message_id=message_id, current_user=current_user)
    except (MessageNotFoundError, ConversationNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ConversationAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except MessageAlreadyExecutedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except MessageHasNoGeneratedSQLError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except SQLValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"message": "Generated SQL failed validation", "errors": exc.errors},
        ) from exc
    except InsufficientRuntimePermissionsError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    # 409, not 400 or 500: the SQL was valid and the database is healthy;
    # another transaction simply held the rows. Retrying is the remedy,
    # which is what this status tells a client.
    except LockContentionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ExecutionTimeoutError as exc:
        raise HTTPException(status_code=status.HTTP_408_REQUEST_TIMEOUT, detail=str(exc)) from exc
    except ExecutionError as exc:
        # Never self-corrected: this is the confirm path, where the caller
        # approved this exact statement. See OrchestrationService.
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return _to_chat_response(result)


@router.post("/providers", response_model=LLMProviderRead, status_code=status.HTTP_201_CREATED)
def create_provider(
    data: LLMProviderCreate,
    service: LLMService = Depends(get_llm_service),
    _: User = Depends(require_permission("ai:providers:write")),
):
    try:
        return service.create_provider(data)
    except LLMProviderAlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("/providers", response_model=list[LLMProviderRead])
def list_providers(
    service: LLMService = Depends(get_llm_service),
    _: User = Depends(require_permission("ai:providers:read")),
) -> list:
    return service.list_providers()


@router.patch("/providers/{provider_id}", response_model=LLMProviderRead)
def update_provider(
    provider_id: UUID,
    data: LLMProviderUpdate,
    service: LLMService = Depends(get_llm_service),
    _: User = Depends(require_permission("ai:providers:write")),
):
    try:
        return service.update_provider(provider_id, data)
    except LLMProviderNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except LLMProviderAlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.delete("/providers/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_provider(
    provider_id: UUID,
    service: LLMService = Depends(get_llm_service),
    _: User = Depends(require_permission("ai:providers:write")),
) -> None:
    try:
        service.delete_provider(provider_id)
    except LLMProviderNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
