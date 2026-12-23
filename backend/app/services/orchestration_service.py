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
        -> check the caller may run that type (RuntimePermissionChecker)
           and may use every table it touches (TableAccessService)
        -> judge whether the SQL answers the question (SQLJudge -- a
           placeholder for now, always "run")
        -> SELECT: execute immediately (ExecutionService)
        -> INSERT/UPDATE/DELETE: defer, return status="confirmation_required"
    Every step is recorded via AuditService.

confirm_query re-fetches the already-persisted generated_sql for a specific
message -- it never re-invokes the LLM, so the SQL that gets confirmed is
guaranteed to be exactly what was already shown to the caller.

Self-correction (_repair_and_retry): a SELECT the database rejects is sent
back to the model together with the error for one corrected attempt. This
runs on the run_query path only, and only for SELECT. Both restrictions are
the same restriction: a repair produces SQL nobody has approved, so it can
only be applied where nothing was approved in the first place. Confirming a
write binds a specific statement -- message_id on this path, a token hash on
the raw /execute path -- and substituting a different statement after that
point would execute something the user never saw. A failed write therefore
just fails, as it did before.

Double-execution guard: get_latest_by_message_id below is a fast-path check
for the common case, not the real guarantee -- two concurrent confirm
requests for the same message could both pass it before either has
inserted its execution record. The actual guarantee is a unique constraint
on QueryExecution.message_id (see app/models/query_execution.py); the
second insert raises IntegrityError, which ExecutionService.execute_sql
translates into the same MessageAlreadyExecutedError this check raises.
"""

from uuid import UUID

from app.ai.judge import SQLJudge, Verdict
from app.core.config import settings
from app.models.user import User
from app.repositories.message_repository import MessageRepository
from app.repositories.query_execution_repository import QueryExecutionRepository
from app.runtime.classifier import StatementType
from app.runtime.confirmation import requires_confirmation
from app.runtime.exceptions import (
    ExecutionError,
    InsufficientRuntimePermissionsError,
    SQLValidationError,
    SyntaxExecutionError,
)
from app.runtime.permissions import RuntimePermissionChecker
from app.runtime.validator import SQLValidator
from app.schemas.execution import ExecuteRequest
from app.schemas.sql_generation import SQLGenerationResult
from app.services.audit_service import AuditService
from app.services.conversation_service import ConversationService
from app.services.exceptions import (
    MessageAlreadyExecutedError,
    MessageHasNoGeneratedSQLError,
    MessageNotFoundError,
    RepairScopeViolationError,
    SQLGenerationFailedError,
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
        permission_checker: RuntimePermissionChecker | None = None,
        judge: SQLJudge | None = None,
    ) -> None:
        self.sql_generation_service = sql_generation_service
        self.conversation_service = conversation_service
        self.message_repository = message_repository
        self.execution_service = execution_service
        self.execution_repository = execution_repository
        self.rbac_service = rbac_service
        self.audit_service = audit_service
        self.validator = validator or SQLValidator()
        self.permission_checker = permission_checker or RuntimePermissionChecker()
        self.judge = judge or SQLJudge()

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
            metadata={
                "conversation_id": str(conversation_id) if conversation_id else None,
                # Kept here because the chat itself can be deleted by its owner.
                "question": message,
            },
        )

        try:
            chat_result = self.sql_generation_service.chat(
                connection_id=connection_id,
                message=message,
                conversation_id=conversation_id,
                current_user=current_user,
            )
        except SQLGenerationFailedError as exc:
            # The caller is only told to try again, so the reason is kept here.
            self.audit_service.record_event(
                event_type="SQL_GENERATION_FAILED",
                actor_id=current_user.id,
                resource_id=connection_id,
                metadata={
                    "conversation_id": str(conversation_id) if conversation_id else None,
                    "question": message,
                    "reason": str(exc),
                },
            )
            raise

        self.audit_service.record_event(
            event_type="SQL_GENERATED",
            actor_id=current_user.id,
            resource_id=chat_result.message_id,
            # The question again, beside the message id: CHAT_CREATED is written
            # before the message exists, so this row is what links the question
            # to the SQL and to the execution that followed.
            metadata={
                "conversation_id": str(chat_result.conversation_id),
                "question": message,
                "sql": chat_result.sql,
            },
        )

        if not chat_result.sql.strip():
            # The LLM declined to answer -- a valid outcome, nothing to
            # validate or execute.
            chat_result.status = "no_query"
            return chat_result

        try:
            self._validate_and_execute_or_defer(
                chat_result,
                question=message,
                current_user=current_user,
                connection_id=connection_id,
            )
        except ExecutionError as exc:
            # Raises if the failure isn't repairable or the repair doesn't
            # land, so the caller still gets a database error either way.
            self._repair_and_retry(
                chat_result,
                error=exc,
                question=message,
                connection_id=connection_id,
                current_user=current_user,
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
            # Both persisted at generation time. Confirming never re-invokes
            # the LLM, so these are exactly the words the caller was shown
            # when they decided.
            explanation=message.content,
            provider="",
            sql_explanation=message.sql_explanation or "",
        )

        self._validate_and_execute_or_defer(
            chat_result,
            question=None,
            current_user=current_user,
            connection_id=conversation.connection_id,
            via_confirm=True,
        )
        return chat_result

    def _validate_and_execute_or_defer(
        self,
        chat_result: ChatResult,
        *,
        question: str | None,
        current_user: User,
        connection_id: UUID,
        via_confirm: bool = False,
        expect: StatementType | None = None,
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

        # Checked before anything is assigned or executed. Only the repair
        # path passes `expect`; see RepairScopeViolationError for what it is
        # holding back.
        if expect is not None and statement_type is not expect:
            raise RepairScopeViolationError(
                f"Self-correction produced a {statement_type.value} statement, "
                f"but only {expect.value} is permitted on this path"
            )

        chat_result.statement_type = statement_type.value

        # Before the preview, not just before execution: a preview really runs
        # the statement and rolls it back, so it needs the same permission.
        # ExecutionService checks again when the statement executes.
        granted_permissions = self.rbac_service.get_all_permission_codes(current_user)
        try:
            self.permission_checker.check(statement_type, granted_permissions)
        except InsufficientRuntimePermissionsError as exc:
            self.audit_service.record_permission_denied(
                actor_id=current_user.id,
                connection_id=connection_id,
                sql=chat_result.sql,
                statement_type=statement_type.value,
                required_permission=exc.required,
                message_id=chat_result.message_id,
            )
            raise

        self.execution_service.check_table_access(
            connection_id,
            sql=chat_result.sql,
            statement_type=statement_type,
            current_user=current_user,
            message_id=chat_result.message_id,
        )

        # Not on confirm: that statement was judged before it was shown, and a
        # person has since approved it.
        if not via_confirm:
            verdict = self.judge.judge(question=question, sql=chat_result.sql)
            if verdict is not Verdict.RUN:
                # Asking the user to clarify, and refusing, come with the model.
                raise NotImplementedError(f"No handling yet for verdict '{verdict.value}'")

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

    # ------------------------------------------------------------------
    # Self-correction
    # ------------------------------------------------------------------

    def _repair_and_retry(
        self,
        chat_result: ChatResult,
        *,
        error: ExecutionError,
        question: str,
        connection_id: UUID,
        current_user: User,
    ) -> None:
        """
        Give the model the database's error and run its correction.

        Mutates *chat_result* in place on success, so the caller returns the
        corrected statement, its new message id, and the SQL that failed.
        Always raises an ExecutionError if the query does not end up running
        -- there is no path here that swallows a failure and returns a
        result that looks fine.

        Every exit is audited. A query that needed a second attempt is a
        signal about the schema, the prompt or the model, and it is invisible
        from the outside once the corrected answer succeeds.
        """
        if not self._is_repairable(chat_result, error):
            raise error

        original_sql = chat_result.sql
        original_message_id = chat_result.message_id
        last_error = error

        for attempt in range(1, settings.sql_repair_max_attempts + 1):
            self.audit_service.record_event(
                event_type="SQL_REPAIR_ATTEMPTED",
                actor_id=current_user.id,
                resource_id=chat_result.message_id,
                metadata={
                    "attempt": attempt,
                    "failed_sql": chat_result.sql,
                    # The sanitized message, deliberately -- the fuller text
                    # from ExecutionError.diagnostic() goes to the model and
                    # nowhere else.
                    "error": str(last_error),
                },
            )

            try:
                repair = self.sql_generation_service.repair(
                    connection_id=connection_id,
                    conversation_id=chat_result.conversation_id,
                    question=question,
                    failed_sql=chat_result.sql,
                    db_error=last_error.diagnostic(),
                    current_user=current_user,
                )
            except SQLGenerationFailedError as exc:
                # The retry is best-effort; the database error is the real
                # answer to the caller's question, so a provider failure on
                # top of it must not replace it with a 502.
                self._audit_repair_abandoned(
                    chat_result,
                    current_user,
                    attempt=attempt,
                    reason="generation_failed",
                    original_message_id=original_message_id,
                )
                raise last_error from exc

            if not repair.sql.strip():
                # The model was told to decline rather than guess twice.
                self._audit_repair_abandoned(
                    chat_result,
                    current_user,
                    attempt=attempt,
                    reason="model_declined",
                    original_message_id=original_message_id,
                )
                raise last_error

            chat_result.message_id = repair.message_id
            chat_result.sql = repair.sql
            chat_result.explanation = repair.explanation
            chat_result.sql_explanation = repair.sql_explanation
            chat_result.provider = repair.provider
            chat_result.repair_attempts = attempt
            chat_result.original_sql = original_sql

            try:
                # The full path again, not a shortcut around it: the
                # corrected statement is re-validated, re-classified and
                # re-permission-checked, and writes its own execution
                # record. It has no more standing than the first attempt.
                self._validate_and_execute_or_defer(
                    chat_result,
                    question=question,
                    current_user=current_user,
                    connection_id=connection_id,
                    expect=StatementType.SELECT,
                )
            except (RepairScopeViolationError, SQLValidationError) as exc:
                reason = (
                    "not_a_select"
                    if isinstance(exc, RepairScopeViolationError)
                    else "failed_validation"
                )
                self._audit_repair_abandoned(
                    chat_result,
                    current_user,
                    attempt=attempt,
                    reason=reason,
                    original_message_id=original_message_id,
                )
                raise last_error from exc
            except ExecutionError as exc:
                # Still broken. Carry the newer error into the next attempt
                # (if the cap allows one) -- it describes the statement the
                # model most recently wrote, which is what it needs to see.
                last_error = exc
                continue

            self.audit_service.record_event(
                event_type="SQL_REPAIR_SUCCEEDED",
                actor_id=current_user.id,
                resource_id=chat_result.message_id,
                metadata={
                    "attempts": attempt,
                    "original_message_id": str(original_message_id),
                    "original_sql": original_sql,
                    "repaired_sql": chat_result.sql,
                },
            )
            return

        self._audit_repair_abandoned(
            chat_result,
            current_user,
            attempt=settings.sql_repair_max_attempts,
            reason="attempts_exhausted",
            original_message_id=original_message_id,
        )
        raise last_error

    @staticmethod
    def _is_repairable(chat_result: ChatResult, error: ExecutionError) -> bool:
        """
        Whether *error* is worth spending another LLM call and execution on.

        SELECT only -- see the module docstring.

        SyntaxExecutionError only, which maps from ProgrammingError and so
        covers the whole family this is meant for: syntax errors, unknown
        columns, unknown tables, wrong argument types. Those are the
        failures where the database has stated exactly what is wrong and a
        model holding the schema can act on it.

        Everything else is excluded because retrying it is useless or
        harmful. A timeout would be re-run at full cost with no reason to
        expect a different outcome, doubling the load on a database that
        just showed it was struggling. An unreachable database will still be
        unreachable. A constraint violation only reaches here from a write,
        which is already excluded.
        """
        return (
            settings.sql_repair_enabled
            and settings.sql_repair_max_attempts > 0
            and chat_result.statement_type == StatementType.SELECT.value
            and isinstance(error, SyntaxExecutionError)
        )

    def _audit_repair_abandoned(
        self,
        chat_result: ChatResult,
        current_user: User,
        *,
        attempt: int,
        reason: str,
        original_message_id: UUID,
    ) -> None:
        self.audit_service.record_event(
            event_type="SQL_REPAIR_ABANDONED",
            actor_id=current_user.id,
            resource_id=original_message_id,
            metadata={
                "attempt": attempt,
                "reason": reason,
                "last_sql": chat_result.sql,
            },
        )
