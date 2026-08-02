"""
app/services/orchestration_service.py

Internal service that wires the AI Query Engine and the SQL Runtime into
one pipeline. This is NOT a public API concept -- from the client's
perspective the whole thing is just chat. Both entry points below are
exposed as POST /ai/chat and POST /ai/chat/{message_id}/confirm in
app/api/routes/ai.py.

Pipeline (run_query):
    SQLGenerationService.chat() (unchanged: authorize connection, load
    schema, generate SQL, persist conversation + message)
        -> validate the generated SQL (SQLValidator)
        -> determine query type
        -> SELECT: execute immediately (ExecutionService)
        -> INSERT/UPDATE/DELETE: defer, return status="confirmation_required"
    Every step is recorded via AuditService.

confirm_query re-fetches the already-persisted generated_sql for a specific
message -- it never re-invokes the LLM, so the SQL that gets confirmed is
guaranteed to be exactly what was already shown to the caller.

Double-execution guard: get_latest_by_message_id below is a fast-path check
for the common case, not the real guarantee -- two concurrent confirm
requests for the same message could both pass it before either has
inserted its execution record. The actual guarantee is a unique constraint
on QueryExecution.message_id (see app/models/query_execution.py); the
second insert raises IntegrityError, which ExecutionService.execute_sql
translates into the same MessageAlreadyExecutedError this check raises.
"""

from uuid import UUID

from app.models.user import User
from app.repositories.message_repository import MessageRepository
from app.repositories.query_execution_repository import QueryExecutionRepository
from app.runtime.classifier import StatementType
from app.runtime.confirmation import requires_confirmation
from app.runtime.exceptions import SQLValidationError
from app.runtime.validator import SQLValidator
from app.schemas.execution import ExecuteRequest
from app.schemas.sql_generation import SQLGenerationResult
from app.services.audit_service import AuditService
from app.services.conversation_service import ConversationService
from app.services.exceptions import (
    MessageAlreadyExecutedError,
    MessageHasNoGeneratedSQLError,
    MessageNotFoundError,
)
from app.services.execution_service import ExecutionService
from app.services.rbac_service import RBACService
from app.services.sql_generation_service import ChatResult, SQLGenerationService


class OrchestrationService:
    def __init__(
        self,
        sql_generation_service: SQLGenerationService,
        conversation_service: ConversationService,
        message_repository: MessageRepository,
        execution_service: ExecutionService,
        execution_repository: QueryExecutionRepository,
        rbac_service: RBACService,
        audit_service: AuditService,
        validator: SQLValidator | None = None,
    ) -> None:
        self.sql_generation_service = sql_generation_service
        self.conversation_service = conversation_service
        self.message_repository = message_repository
        self.execution_service = execution_service
        self.execution_repository = execution_repository
        self.rbac_service = rbac_service
        self.audit_service = audit_service
        self.validator = validator or SQLValidator()

    def run_query(
        self,
        *,
        connection_id: UUID,
        message: str,
        conversation_id: UUID | None,
        current_user: User,
    ) -> ChatResult:
        self.audit_service.record_event(
            event_type="CHAT_CREATED",
            actor_id=current_user.id,
            resource_id=connection_id,
            metadata={"conversation_id": str(conversation_id) if conversation_id else None},
        )

        chat_result = self.sql_generation_service.chat(
            connection_id=connection_id,
            message=message,
            conversation_id=conversation_id,
            current_user=current_user,
        )

        self.audit_service.record_event(
            event_type="SQL_GENERATED",
            actor_id=current_user.id,
            resource_id=chat_result.message_id,
            metadata={"conversation_id": str(chat_result.conversation_id), "sql": chat_result.sql},
        )

        if not chat_result.sql.strip():
            # The LLM declined to answer -- a valid outcome, nothing to
            # validate or execute.
            chat_result.status = "no_query"
            return chat_result

        self._validate_and_execute_or_defer(
            chat_result, current_user=current_user, connection_id=connection_id
        )
        return chat_result

    def confirm_query(self, *, message_id: UUID, current_user: User) -> ChatResult:
        message = self.message_repository.get_by_id(message_id)
        if message is None:
            raise MessageNotFoundError(f"Message '{message_id}' not found")

        # Reuses the existing conversation ownership check (superuser bypass
        # included) -- a message can only be confirmed by whoever can see
        # the conversation it belongs to.
        conversation = self.conversation_service.get_conversation(
            message.conversation_id, current_user=current_user
        )

        if self.execution_repository.get_latest_by_message_id(message_id) is not None:
            raise MessageAlreadyExecutedError(
                f"Message '{message_id}' has already been executed"
            )

        if not message.generated_sql:
            raise MessageHasNoGeneratedSQLError(
                f"Message '{message_id}' has no generated SQL to execute"
            )

        chat_result = ChatResult(
            conversation_id=conversation.id,
            message_id=message.id,
            sql=message.generated_sql,
            explanation=message.content,
            provider="",
        )

        self._validate_and_execute_or_defer(
            chat_result,
            current_user=current_user,
            connection_id=conversation.connection_id,
            via_confirm=True,
        )
        return chat_result

    def _validate_and_execute_or_defer(
        self,
        chat_result: ChatResult,
        *,
        current_user: User,
        connection_id: UUID,
        via_confirm: bool = False,
    ) -> None:
        validation = self.validator.validate(chat_result.sql)
        self.audit_service.record_event(
            event_type="SQL_VALIDATED",
            actor_id=current_user.id,
            resource_id=chat_result.message_id,
            metadata={
                "is_valid": validation.is_valid,
                "statement_type": validation.statement_type,
                "errors": validation.errors,
            },
        )
        if not validation.is_valid:
            raise SQLValidationError(validation.errors)

        statement_type = StatementType(validation.statement_type)
        chat_result.statement_type = statement_type.value

        if not via_confirm and requires_confirmation(statement_type):
            # Take the preview before telling the client to confirm. This is
            # the whole reason the confirmation step is meaningful to a
            # non-technical user: the SQL panel shows them a statement they
            # were hired not to be able to read, and this shows them what it
            # would do to their plant's data.
            preview = self.execution_service.preview_write(
                connection_id,
                sql=chat_result.sql,
                statement_type=statement_type,
            )
            chat_result.preview = preview

            self.audit_service.record_event(
                event_type="CONFIRMATION_REQUIRED",
                actor_id=current_user.id,
                resource_id=chat_result.message_id,
                metadata={
                    "statement_type": statement_type.value,
                    # What the user was shown at the moment they decided.
                    "preview_rows_affected": preview.rows_affected,
                    "preview_target_table": preview.target_table,
                },
            )
            chat_result.status = "confirmation_required"
            return

        granted_permissions = self.rbac_service.get_all_permission_codes(current_user)
        execute_request = ExecuteRequest(
            sql_generation_result=SQLGenerationResult(
                sql=chat_result.sql, explanation=chat_result.explanation
            ),
            message_id=chat_result.message_id,
            granted_permissions=granted_permissions,
        )
        # pre_confirmed=via_confirm: reaching here with via_confirm=True means
        # the caller came through /ai/chat/{message_id}/confirm, whose
        # message_id already is a confirmation token -- server-issued, bound to
        # the exact persisted SQL, ownership-checked, and single-use via the
        # unique constraint on QueryExecution.message_id. Issuing a second
        # token for the same act of confirming would be ceremony, not safety.
        # This argument has no HTTP surface; see ExecutionService.execute_sql.
        execution_response = self.execution_service.execute_sql(
            connection_id,
            execute_request,
            current_user=current_user,
            pre_confirmed=via_confirm,
        )
        chat_result.status = "executed"
        chat_result.execution = execution_response
