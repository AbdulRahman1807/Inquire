from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.auth.tokens import InvalidTokenError, decode_access_token
from app.core.rate_limit import chat_rate_limiter, login_rate_limiter
from app.db.session import get_db
from app.models.user import User
from app.repositories.audit_log_repository import AuditLogRepository
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.database_connection_repository import DatabaseConnectionRepository
from app.repositories.execution_confirmation_repository import ExecutionConfirmationRepository
from app.repositories.llm_provider_repository import LLMProviderRepository
from app.repositories.message_repository import MessageRepository
from app.repositories.permission_repository import PermissionRepository
from app.repositories.query_execution_repository import QueryExecutionRepository
from app.repositories.role_repository import RoleRepository
from app.repositories.role_table_access_repository import RoleTableAccessRepository
from app.repositories.schema_note_repository import SchemaNoteRepository
from app.repositories.schema_snapshot_repository import SchemaSnapshotRepository
from app.repositories.user_repository import UserRepository
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.context_service import ContextService
from app.services.conversation_service import ConversationService
from app.services.database_connection_service import DatabaseConnectionService
from app.services.execution_service import ExecutionService
from app.services.llm_service import LLMService
from app.services.metadata_service import MetadataService
from app.services.orchestration_service import OrchestrationService
from app.services.prompt_service import PromptService
from app.services.rbac_service import RBACService
from app.services.schema_note_service import SchemaNoteService
from app.services.sql_generation_service import SQLGenerationService
from app.services.table_access_service import TableAccessService
from app.services.user_service import UserService

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def get_user_repository(db: Session = Depends(get_db)) -> UserRepository:
    return UserRepository(db)


def get_role_repository(db: Session = Depends(get_db)) -> RoleRepository:
    return RoleRepository(db)


def get_permission_repository(db: Session = Depends(get_db)) -> PermissionRepository:
    return PermissionRepository(db)


def get_auth_service(
    user_repository: UserRepository = Depends(get_user_repository),
    role_repository: RoleRepository = Depends(get_role_repository),
) -> AuthService:
    return AuthService(user_repository, role_repository)


def get_rbac_service(
    role_repository: RoleRepository = Depends(get_role_repository),
    permission_repository: PermissionRepository = Depends(get_permission_repository),
    user_repository: UserRepository = Depends(get_user_repository),
) -> RBACService:
    return RBACService(role_repository, permission_repository, user_repository)


def get_user_service(
    user_repository: UserRepository = Depends(get_user_repository),
) -> UserService:
    return UserService(user_repository)


def get_database_connection_repository(
    db: Session = Depends(get_db),
) -> DatabaseConnectionRepository:
    return DatabaseConnectionRepository(db)


def get_database_connection_service(
    repository: DatabaseConnectionRepository = Depends(get_database_connection_repository),
) -> DatabaseConnectionService:
    return DatabaseConnectionService(repository)


def get_schema_snapshot_repository(db: Session = Depends(get_db)) -> SchemaSnapshotRepository:
    return SchemaSnapshotRepository(db)


def get_metadata_service(
    snapshot_repository: SchemaSnapshotRepository = Depends(get_schema_snapshot_repository),
    connection_repository: DatabaseConnectionRepository = Depends(get_database_connection_repository),
    database_connection_service: DatabaseConnectionService = Depends(get_database_connection_service),
) -> MetadataService:
    return MetadataService(snapshot_repository, connection_repository, database_connection_service)


def get_conversation_repository(db: Session = Depends(get_db)) -> ConversationRepository:
    return ConversationRepository(db)


def get_message_repository(db: Session = Depends(get_db)) -> MessageRepository:
    return MessageRepository(db)


def get_llm_provider_repository(db: Session = Depends(get_db)) -> LLMProviderRepository:
    return LLMProviderRepository(db)


def get_conversation_service(
    conversation_repository: ConversationRepository = Depends(get_conversation_repository),
    message_repository: MessageRepository = Depends(get_message_repository),
) -> ConversationService:
    return ConversationService(conversation_repository, message_repository)


def get_llm_service(
    repository: LLMProviderRepository = Depends(get_llm_provider_repository),
) -> LLMService:
    return LLMService(repository)


def get_table_access_service(
    db: Session = Depends(get_db),
    role_repository: RoleRepository = Depends(get_role_repository),
    connection_repository: DatabaseConnectionRepository = Depends(get_database_connection_repository),
    snapshot_repository: SchemaSnapshotRepository = Depends(get_schema_snapshot_repository),
) -> TableAccessService:
    return TableAccessService(
        RoleTableAccessRepository(db), role_repository, connection_repository, snapshot_repository
    )


def get_schema_note_repository(db: Session = Depends(get_db)) -> SchemaNoteRepository:
    return SchemaNoteRepository(db)


def get_schema_note_service(
    repository: SchemaNoteRepository = Depends(get_schema_note_repository),
    connection_service: DatabaseConnectionService = Depends(get_database_connection_service),
    metadata_service: MetadataService = Depends(get_metadata_service),
    table_access_service: TableAccessService = Depends(get_table_access_service),
) -> SchemaNoteService:
    return SchemaNoteService(repository, connection_service, metadata_service, table_access_service)


def get_context_service(
    snapshot_repository: SchemaSnapshotRepository = Depends(get_schema_snapshot_repository),
    message_repository: MessageRepository = Depends(get_message_repository),
    table_access_service: TableAccessService = Depends(get_table_access_service),
    note_repository: SchemaNoteRepository = Depends(get_schema_note_repository),
) -> ContextService:
    return ContextService(
        snapshot_repository, message_repository, table_access_service, note_repository
    )


def get_prompt_service() -> PromptService:
    return PromptService()


def get_sql_generation_service(
    conversation_service: ConversationService = Depends(get_conversation_service),
    context_service: ContextService = Depends(get_context_service),
    prompt_service: PromptService = Depends(get_prompt_service),
    llm_service: LLMService = Depends(get_llm_service),
    database_connection_service: DatabaseConnectionService = Depends(get_database_connection_service),
) -> SQLGenerationService:
    return SQLGenerationService(
        conversation_service, context_service, prompt_service, llm_service, database_connection_service
    )


def get_audit_log_repository(db: Session = Depends(get_db)) -> AuditLogRepository:
    return AuditLogRepository(db)


def get_audit_service(
    repository: AuditLogRepository = Depends(get_audit_log_repository),
) -> AuditService:
    return AuditService(repository)


def get_query_execution_repository(db: Session = Depends(get_db)) -> QueryExecutionRepository:
    return QueryExecutionRepository(db)


def get_execution_confirmation_repository(
    db: Session = Depends(get_db),
) -> ExecutionConfirmationRepository:
    return ExecutionConfirmationRepository(db)


def get_execution_service(
    connection_repository: DatabaseConnectionRepository = Depends(get_database_connection_repository),
    execution_repository: QueryExecutionRepository = Depends(get_query_execution_repository),
    audit_service: AuditService = Depends(get_audit_service),
    confirmation_repository: ExecutionConfirmationRepository = Depends(
        get_execution_confirmation_repository
    ),
    table_access_service: TableAccessService = Depends(get_table_access_service),
) -> ExecutionService:
    return ExecutionService(
        connection_repository=connection_repository,
        execution_repository=execution_repository,
        audit_service=audit_service,
        table_access_service=table_access_service,
        confirmation_repository=confirmation_repository,
    )


def get_orchestration_service(
    sql_generation_service: SQLGenerationService = Depends(get_sql_generation_service),
    conversation_service: ConversationService = Depends(get_conversation_service),
    message_repository: MessageRepository = Depends(get_message_repository),
    execution_service: ExecutionService = Depends(get_execution_service),
    execution_repository: QueryExecutionRepository = Depends(get_query_execution_repository),
    rbac_service: RBACService = Depends(get_rbac_service),
    audit_service: AuditService = Depends(get_audit_service),
) -> OrchestrationService:
    return OrchestrationService(
        sql_generation_service=sql_generation_service,
        conversation_service=conversation_service,
        message_repository=message_repository,
        execution_service=execution_service,
        execution_repository=execution_repository,
        rbac_service=rbac_service,
        audit_service=audit_service,
    )


def get_current_user(
    token: str = Depends(oauth2_scheme),
    user_repository: UserRepository = Depends(get_user_repository),
) -> User:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    try:
        payload = decode_access_token(token)
        user_id = UUID(payload.sub)
    except (InvalidTokenError, ValueError) as exc:
        raise credentials_error from exc

    user = user_repository.get_by_id(user_id)

    if user is None or not user.is_active:
        raise credentials_error

    return user


def rate_limit_login(request: Request) -> None:
    """Throttle unauthenticated login attempts per client IP."""
    client_host = request.client.host if request.client else "unknown"
    login_rate_limiter.check(f"login:{client_host}")


def rate_limit_chat(current_user: User = Depends(get_current_user)) -> None:
    """Throttle chat/LLM calls per authenticated user."""
    chat_rate_limiter.check(f"chat:{current_user.id}")


def require_permission(code: str):
    """
    Dependency factory: returns a dependency that 401s if unauthenticated
    and 403s if authenticated but missing the given permission code.

    Usage: current_user: User = Depends(require_permission("roles:write"))
    """

    def dependency(
        current_user: User = Depends(get_current_user),
        rbac_service: RBACService = Depends(get_rbac_service),
    ) -> User:
        if not rbac_service.user_has_permission(current_user, code):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required permission: {code}",
            )
        return current_user

    return dependency
