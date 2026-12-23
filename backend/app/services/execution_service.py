"""
app/services/execution_service.py

Orchestration layer for the SQL Runtime pipeline.

Pipeline order:
  1. Load DatabaseConnection (read-only, via repository)
  2. Build engine via connector registry (reuses existing connector logic)
  3. Validate SQL (SQLValidator)
  4. Check runtime permissions (RuntimePermissionChecker), then that every
     table the statement touches was granted to the caller (TableAccessService)
  5. Confirmation gate — destructive statements stop here unless they carry
     a valid single-use token (see _issue_confirmation/_consume_confirmation)
  6. Persist PENDING execution record (with a validation/permission snapshot)
  7. Execute SQL (SQLExecutor)
  8. Update execution record (SUCCESS / ERROR / TIMEOUT)
  9. Emit audit event (AuditService)
 10. Format result (ResultFormatter)
 11. Return ExecutionResponse

The confirmation gate deliberately sits *after* the permission check: a
caller who isn't allowed to DELETE at all should get a 403 immediately,
rather than a token they can never spend.

This service is framework-agnostic. No HTTPException here.
All domain errors are raised as typed exceptions from app.runtime.exceptions
or app.services.exceptions — the route layer translates them to HTTP.
"""

import hashlib
import secrets
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.engine import Engine

from app.connectors.base import ConnectionParams
from app.connectors.registry import get_connector
from app.core.config import settings
from app.core.encryption import decrypt
from app.models.database_connection import DatabaseConnection
from app.models.execution_confirmation import ExecutionConfirmation
from app.models.query_execution import ExecutionStatus, QueryExecution, StatementTypeDB
from app.models.user import User
from app.repositories.database_connection_repository import DatabaseConnectionRepository
from app.repositories.execution_confirmation_repository import ExecutionConfirmationRepository
from app.repositories.query_execution_repository import QueryExecutionRepository
from app.runtime.classifier import StatementType
from app.runtime.confirmation import requires_confirmation
from app.runtime.exceptions import (
    ConfirmationTokenError,
    ExecutionError,
    ExecutionTimeoutError,
    InsufficientRuntimePermissionsError,
    SQLRuntimeError,
    SQLValidationError,
    TableAccessDeniedError,
)
from app.runtime.executor import SQLExecutor
from app.runtime.formatter import ResultFormatter
from app.runtime.models import ValidationResult
from app.runtime.permissions import RuntimePermissionChecker
from app.runtime.validator import SQLValidator
from app.runtime.models import PreviewResult
from app.schemas.execution import (
    ConfirmationChallenge,
    ExecuteRequest,
    ExecutionResponse,
    ExplainRequest,
    QueryExecutionListResponse,
    QueryExecutionRead,
    WritePreview,
)
from app.services.audit_service import AuditService
from app.services.exceptions import DatabaseConnectionNotFoundError, MessageAlreadyExecutedError
from app.services.table_access_service import TableAccessService


class ExecutionService:
    """
    Orchestrates the full SQL Runtime pipeline.

    Accepts pre-validated, pre-generated SQL and handles:
    - validation
    - permission checks
    - execution history persistence
    - execution
    - result formatting

    Does NOT:
    - generate SQL
    - call LLMs
    - build prompts
    - implement RBAC (only consumes already-resolved permissions)
    """

    def __init__(
        self,
        connection_repository: DatabaseConnectionRepository,
        execution_repository: QueryExecutionRepository,
        audit_service: AuditService,
        table_access_service: TableAccessService,
        confirmation_repository: ExecutionConfirmationRepository | None = None,
        validator: SQLValidator | None = None,
        permission_checker: RuntimePermissionChecker | None = None,
        executor: SQLExecutor | None = None,
        formatter: ResultFormatter | None = None,
    ) -> None:
        self._connections = connection_repository
        self._executions = execution_repository
        self._audit_service = audit_service
        self._table_access = table_access_service
        self._confirmations = confirmation_repository
        # Allow injection of collaborators for testability; default to real impls.
        self._validator = validator or SQLValidator()
        self._permission_checker = permission_checker or RuntimePermissionChecker()
        self._executor = executor or SQLExecutor()
        self._formatter = formatter or ResultFormatter()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def execute_sql(
        self,
        connection_id: UUID,
        request: ExecuteRequest,
        *,
        current_user: User,
        pre_confirmed: bool = False,
    ) -> ExecutionResponse:
        """
        Execute the SQL in *request* against the specified database connection.

        A destructive statement (anything but SELECT) does not execute on its
        first call: it comes back with status="confirmation_required" and a
        single-use token, which must be resubmitted with the identical request
        to run. See _issue_confirmation.

        `pre_confirmed` is an internal, in-process argument -- deliberately NOT
        a field on ExecuteRequest, so there is no HTTP surface through which a
        client can set it. Only OrchestrationService passes it, for the
        /ai/chat/{message_id}/confirm path, whose message_id already provides
        the same guarantees (server-issued, bound to exact persisted SQL,
        ownership-checked, single-use via the unique constraint on
        QueryExecution.message_id). Bolting a second token onto that flow
        would add ceremony without adding a guarantee.

        Raises:
            DatabaseConnectionNotFoundError: if the connection does not exist
            SQLValidationError: if SQL fails validation
            InsufficientRuntimePermissionsError: if caller lacks execution permission
            ConfirmationTokenError: if a supplied token can't authorise this statement
            MessageAlreadyExecutedError: if request.message_id was already executed
                (including a concurrent request for the same message racing this one)
            ExecutionError (and subclasses): if the database raises an error
        """
        connection = self._get_connection(connection_id)

        # --- Validate ---------------------------------------------------
        validation = self._validator.validate(request.sql_generation_result.sql)
        if not validation.is_valid:
            raise SQLValidationError(validation.errors)

        statement_type = StatementType(validation.statement_type)

        # --- Permission check -------------------------------------------
        try:
            self._permission_checker.check(statement_type, request.granted_permissions)
        except InsufficientRuntimePermissionsError as exc:
            self._audit_service.record_permission_denied(
                actor_id=current_user.id,
                connection_id=connection.id,
                sql=request.sql_generation_result.sql,
                statement_type=statement_type.value,
                required_permission=exc.required,
                message_id=request.message_id,
            )
            raise

        self.check_table_access(
            connection.id,
            sql=request.sql_generation_result.sql,
            statement_type=statement_type,
            current_user=current_user,
            message_id=request.message_id,
        )

        # --- Confirmation gate ------------------------------------------
        # Before any engine is built or any record is written: a challenge
        # means nothing happened at all.
        if requires_confirmation(statement_type) and not pre_confirmed:
            if not request.confirmation_token:
                return self._issue_confirmation(
                    connection=connection,
                    user=current_user,
                    sql=request.sql_generation_result.sql,
                    statement_type=statement_type,
                )
            self._consume_confirmation(
                request.confirmation_token,
                connection=connection,
                user=current_user,
                sql=request.sql_generation_result.sql,
                statement_type=statement_type,
            )

        engine = self._build_engine(connection)

        # --- Persist PENDING record ------------------------------------
        # A duplicate message_id here means two concurrent requests (e.g. a
        # double-clicked confirm) both passed an earlier "not yet executed"
        # check for the same message -- the unique constraint on
        # QueryExecution.message_id lets only one of them win this insert.
        try:
            execution_record = self._create_pending_record(
                connection=connection,
                user=current_user,
                sql=request.sql_generation_result.sql,
                statement_type=statement_type,
                message_id=request.message_id,
                validation=validation,
                granted_permissions=request.granted_permissions,
            )
        except IntegrityError as exc:
            # The engine is built by this point but the execute block's
            # `finally: engine.dispose()` is never entered on this path, so
            # dispose it here or the connection pool leaks one engine per
            # duplicate confirm.
            engine.dispose()
            if request.message_id is not None:
                raise MessageAlreadyExecutedError(
                    f"Message '{request.message_id}' has already been executed"
                ) from exc
            raise

        # --- Execute ----------------------------------------------------
        timeout = request.timeout_seconds or settings.execution_timeout_seconds
        max_rows = settings.max_execution_rows

        try:
            raw_result = self._executor.execute(
                engine,
                request.sql_generation_result.sql,
                statement_type=statement_type,
                timeout_seconds=timeout,
                max_rows=max_rows,
                limit=request.limit,
                offset=request.offset,
            )
        except ExecutionTimeoutError as exc:
            self._finalize_record(execution_record, status=ExecutionStatus.TIMEOUT, error=exc)
            self._emit_audit_event(execution_record)
            raise
        except ExecutionError as exc:
            self._finalize_record(execution_record, status=ExecutionStatus.ERROR, error=exc)
            self._emit_audit_event(execution_record)
            raise
        finally:
            engine.dispose()

        # --- Finalize record -------------------------------------------
        self._finalize_record(
            execution_record,
            status=ExecutionStatus.SUCCESS,
            duration_ms=raw_result.execution_time_ms,
            row_count=raw_result.rows_affected,
        )
        self._emit_audit_event(execution_record)

        # --- Format & return -------------------------------------------
        return ExecutionResponse(
            **self._formatter.format_success(raw_result), execution_id=execution_record.id
        )

    def explain_sql(
        self,
        connection_id: UUID,
        request: ExplainRequest,
        *,
        current_user: User,
    ) -> ExecutionResponse:
        """
        Run EXPLAIN [ANALYZE] on the SQL in *request*.

        Runs read-only, so ANALYZE on a write is refused by the database.
        The result is not persisted to execution history, but the request is
        audited, blocked attempts included.
        """
        connection = self._get_connection(connection_id)

        # Validate (must be a DML statement)
        validation = self._validator.validate(request.sql_generation_result.sql)
        if not validation.is_valid:
            raise SQLValidationError(validation.errors)

        # Explain requires its own permission
        self._permission_checker.check_explain(request.granted_permissions)
        self.check_table_access(
            connection.id,
            sql=request.sql_generation_result.sql,
            statement_type=StatementType(validation.statement_type),
            current_user=current_user,
        )

        engine = self._build_engine(connection)
        timeout = request.timeout_seconds or settings.execution_timeout_seconds
        status, error = "error", None

        try:
            explain_result = self._executor.explain(
                engine,
                request.sql_generation_result.sql,
                analyze=request.analyze,
                timeout_seconds=timeout,
            )
            status = "success"
        except SQLRuntimeError as exc:
            error = str(exc)
            raise
        finally:
            engine.dispose()
            self._audit_service.record_event(
                event_type="SQL_EXPLAINED",
                actor_id=current_user.id,
                resource_id=connection.id,
                metadata={
                    "sql": request.sql_generation_result.sql,
                    "statement_type": validation.statement_type,
                    "analyze": request.analyze,
                    "status": status,
                    "error": error,
                },
            )

        return ExecutionResponse(**self._formatter.format_explain(explain_result))

    def check_table_access(
        self,
        connection_id: UUID,
        *,
        sql: str,
        statement_type: StatementType,
        current_user: User,
        message_id: UUID | None = None,
    ) -> None:
        """
        Refuse, and audit, a statement that touches a table the caller was
        not given. Public because the chat pipeline has to ask before it
        previews a write; everything else here asks for itself.
        """
        connection = self._get_connection(connection_id)
        try:
            self._table_access.check(
                current_user, connection, sql=sql, statement_type=statement_type
            )
        except TableAccessDeniedError as exc:
            self._audit_service.record_permission_denied(
                actor_id=current_user.id,
                connection_id=connection.id,
                sql=sql,
                statement_type=statement_type.value,
                required_permission=exc.required,
                message_id=message_id,
            )
            raise

    def get_history(
        self,
        connection_id: UUID,
        *,
        current_user: User,
        granted_permissions: set[str],
        limit: int = 50,
        offset: int = 0,
    ) -> QueryExecutionListResponse:
        """
        Return paginated execution history for a database connection.
        """
        self._permission_checker.check_history(granted_permissions)
        # Verify connection exists (raises DatabaseConnectionNotFoundError)
        self._get_connection(connection_id)

        items, total = self._executions.list_by_connection(
            connection_id, limit=limit, offset=offset
        )
        return QueryExecutionListResponse(
            total=total,
            limit=limit,
            offset=offset,
            items=[QueryExecutionRead.model_validate(item) for item in items],
        )

    def get_execution(
        self,
        execution_id: UUID,
        *,
        granted_permissions: set[str],
    ) -> QueryExecutionRead:
        """Fetch a single execution record by ID."""
        self._permission_checker.check_read(granted_permissions)
        record = self._executions.get_by_id(execution_id)
        if record is None:
            raise ExecutionNotFoundError(f"Execution record '{execution_id}' not found")
        return QueryExecutionRead.model_validate(record)

    # ------------------------------------------------------------------
    # Write preview
    # ------------------------------------------------------------------

    def preview_write(
        self,
        connection_id: UUID,
        *,
        sql: str,
        statement_type: StatementType,
        timeout_seconds: int | None = None,
    ) -> WritePreview:
        """
        What *sql* would change, without changing it.

        Public entry point used by the chat pipeline, which defers a
        destructive statement for confirmation without going through
        execute_sql at all. The raw /execute path gets the same thing folded
        into its confirmation challenge.

        Checks no permissions: the caller must have done that first.
        """
        connection = self._get_connection(connection_id)
        return self._preview_for(connection, sql=sql, statement_type=statement_type,
                                 timeout_seconds=timeout_seconds)

    def _preview_for(
        self,
        connection: DatabaseConnection,
        *,
        sql: str,
        statement_type: StatementType,
        timeout_seconds: int | None = None,
    ) -> WritePreview:
        """
        Preview against an already-loaded connection.

        Never raises. A preview is an aid to the confirmation decision, not a
        precondition for it -- if the target database is unreachable or
        anything else goes wrong here, the user still gets their challenge,
        just without a row count. Failing the whole request because the
        *optional* half of it failed would be the wrong trade.
        """
        engine = None
        try:
            engine = self._build_engine(connection)
            result = self._executor.preview(
                engine,
                sql,
                statement_type=statement_type,
                timeout_seconds=timeout_seconds or settings.execution_timeout_seconds,
            )
        except Exception as exc:  # noqa: BLE001 - deliberately total; see docstring
            result = PreviewResult(
                unavailable_reason=f"Could not preview this statement: {exc.__class__.__name__}"
            )
        finally:
            if engine is not None:
                engine.dispose()

        return _build_write_preview(result, statement_type)

    # ------------------------------------------------------------------
    # Confirmation
    # ------------------------------------------------------------------

    @staticmethod
    def _fingerprint(value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    def _require_confirmation_store(self) -> ExecutionConfirmationRepository:
        """
        Fail closed if no confirmation store was wired in.

        The repository is an optional constructor argument so existing unit
        tests can build an ExecutionService without one. That must never
        silently mean "destructive statements run unconfirmed" in a real
        deployment, so reaching the gate without a store is an error, not a
        bypass.
        """
        if self._confirmations is None:
            raise ConfirmationTokenError(
                "Confirmation is required for this statement but no confirmation "
                "store is configured; refusing to execute."
            )
        return self._confirmations

    def _issue_confirmation(
        self,
        *,
        connection: DatabaseConnection,
        user: User,
        sql: str,
        statement_type: StatementType,
    ) -> ExecutionResponse:
        """
        Mint a single-use token for *sql* and return it instead of executing.

        The token is generated with secrets.token_urlsafe and only its hash is
        stored, so the value in this response is the only copy that will ever
        exist. Nothing is written to execution history here -- no statement
        ran, and a challenge is not an execution.
        """
        store = self._require_confirmation_store()

        preview = self._preview_for(connection, sql=sql, statement_type=statement_type)

        token = secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(seconds=settings.confirmation_token_ttl_seconds)

        record = store.create(
            ExecutionConfirmation(
                token_hash=self._fingerprint(token),
                connection_id=connection.id,
                requested_by_id=user.id,
                sql=sql,
                sql_hash=self._fingerprint(sql),
                statement_type=statement_type.value,
                expires_at=expires_at,
            )
        )

        self._audit_service.record_event(
            event_type="CONFIRMATION_ISSUED",
            actor_id=user.id,
            resource_id=connection.id,
            metadata={
                "confirmation_id": str(record.id),
                "statement_type": statement_type.value,
                "sql": sql,
                "expires_at": expires_at.isoformat(),
                # The count the user was shown when they decided. An auditor
                # asking "what did they think they were approving?" needs this.
                "preview_rows_affected": preview.rows_affected,
                "preview_target_table": preview.target_table,
            },
        )

        return ExecutionResponse(
            success=False,
            status="confirmation_required",
            confirmation=ConfirmationChallenge(
                token=token,
                statement_type=statement_type.value,
                expires_at=expires_at,
                message=(
                    f"{preview.summary} Resubmit the identical request with this "
                    "confirmation_token to go ahead."
                ),
                preview=preview,
            ),
        )

    def _consume_confirmation(
        self,
        token: str,
        *,
        connection: DatabaseConnection,
        user: User,
        sql: str,
        statement_type: StatementType,
    ) -> None:
        """
        Spend *token*, or refuse to execute.

        Order matters here: the token is consumed *first* (atomically, in the
        repository) and only then checked against what it was issued for. That
        means a token submitted with the wrong SQL is burned rather than
        returned to the pool -- which is the behaviour you want, since a
        mismatch is either an attack probing what a token unlocks or a client
        bug, and both deserve a fresh challenge. Verifying before consuming
        would leave a check-then-act race that two concurrent requests could
        both win.
        """
        store = self._require_confirmation_store()

        record = store.consume(self._fingerprint(token), now=datetime.now(timezone.utc))

        # Every rejection below reports the same thing. Distinguishing
        # "expired" from "not yours" from "wrong statement" would tell a
        # caller probing tokens which guess was closest.
        rejection = ConfirmationTokenError(
            "Confirmation token is invalid, expired, already used, or was not "
            "issued for this statement. Resubmit without a token to get a new one."
        )

        if record is None:
            self._audit_confirmation_rejected(user, connection, statement_type, reason="unusable")
            raise rejection

        bound_correctly = (
            record.requested_by_id == user.id
            and record.connection_id == connection.id
            and record.sql_hash == self._fingerprint(sql)
            and record.statement_type == statement_type.value
        )
        if not bound_correctly:
            self._audit_confirmation_rejected(
                user, connection, statement_type, reason="binding_mismatch", record_id=record.id
            )
            raise rejection

        self._audit_service.record_event(
            event_type="CONFIRMATION_CONSUMED",
            actor_id=user.id,
            resource_id=connection.id,
            metadata={
                "confirmation_id": str(record.id),
                "statement_type": statement_type.value,
                "issued_at": record.created_at.isoformat() if record.created_at else None,
            },
        )

    def _audit_confirmation_rejected(
        self,
        user: User,
        connection: DatabaseConnection,
        statement_type: StatementType,
        *,
        reason: str,
        record_id: UUID | None = None,
    ) -> None:
        """A rejected token is a security-relevant event -- record it."""
        self._audit_service.record_event(
            event_type="CONFIRMATION_REJECTED",
            actor_id=user.id,
            resource_id=connection.id,
            metadata={
                "reason": reason,
                "statement_type": statement_type.value,
                "confirmation_id": str(record_id) if record_id else None,
            },
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _get_connection(self, connection_id: UUID) -> DatabaseConnection:
        connection = self._connections.get_by_id(connection_id)
        if connection is None:
            raise DatabaseConnectionNotFoundError(
                f"Database connection '{connection_id}' not found"
            )
        return connection

    def _build_engine(self, connection: DatabaseConnection) -> Engine:
        """
        Build a SQLAlchemy Engine by reusing the existing connector registry.

        We do NOT duplicate URL-building logic here. We call the same registry
        that the DatabaseConnectionService uses, so dialect support is
        automatically consistent.
        """
        params = ConnectionParams(
            host=connection.host,
            port=connection.port,
            database=connection.database,
            username=connection.username,
            password=decrypt(connection.encrypted_password),
            ssl_mode=connection.ssl_mode,
        )
        connector = get_connector(connection.dialect, params)
        # SQLAlchemyConnector._create_engine() is the canonical engine factory.
        engine: Engine = connector._create_engine()
        return engine

    def _create_pending_record(
        self,
        *,
        connection: DatabaseConnection,
        user: User,
        sql: str,
        statement_type: StatementType,
        message_id: UUID | None,
        validation: ValidationResult,
        granted_permissions: set[str],
    ) -> QueryExecution:
        """
        Write the initial PENDING history record before execution begins.

        Captures an immutable snapshot of the validation result and the
        caller's permission set at this moment, so the record stays
        historically accurate even if roles or validation rules change later.
        """
        record = QueryExecution(
            connection_id=connection.id,
            executed_by_id=user.id,
            message_id=message_id,
            sql=sql,
            statement_type=StatementTypeDB(statement_type.value),
            status=ExecutionStatus.PENDING,
            started_at=datetime.now(timezone.utc),
            db_dialect=connection.dialect.value,
            validation_result=asdict(validation),
            permission_snapshot=sorted(granted_permissions),
        )
        return self._executions.create(record)

    def _finalize_record(
        self,
        record: QueryExecution,
        *,
        status: ExecutionStatus,
        duration_ms: float | None = None,
        row_count: int | None = None,
        error: ExecutionError | None = None,
    ) -> None:
        """Update the execution record with the final outcome."""
        now = datetime.now(timezone.utc)
        # If duration_ms wasn't explicitly provided, compute from started_at
        if duration_ms is None and record.started_at:
            elapsed = (now - record.started_at).total_seconds() * 1000
            duration_ms = round(elapsed, 2)

        self._executions.update_completed(
            record,
            status=status,
            finished_at=now,
            duration_ms=duration_ms or 0.0,
            row_count=row_count,
            error_message=str(error) if error else None,
        )

    def _emit_audit_event(self, record: QueryExecution) -> None:
        """Emit an audit event for the completed execution."""
        event_type = "QUERY_EXECUTED" if record.status == ExecutionStatus.SUCCESS else "QUERY_FAILED"
        self._audit_service.record_event(
            event_type=event_type,
            actor_id=record.executed_by_id,
            resource_id=record.connection_id,
            metadata={
                "execution_id": str(record.id),
                "message_id": str(record.message_id) if record.message_id else None,
                "sql": record.sql,
                "status": record.status.value,
                "statement_type": record.statement_type.value,
                "duration_ms": record.duration_ms,
                "error_message": record.error_message,
            },
        )


# ---------------------------------------------------------------------------
# Service-level exception (not in runtime/exceptions.py because it describes
# a missing *execution record*, not a runtime failure)
# ---------------------------------------------------------------------------


class ExecutionNotFoundError(Exception):
    """Raised when a referenced execution record id does not exist."""


# ---------------------------------------------------------------------------
# Preview rendering
# ---------------------------------------------------------------------------

#: Verb and preposition per statement type, so the summary reads like a
#: sentence someone would say out loud rather than a schema dump.
_PREVIEW_PHRASING: dict[StatementType, tuple[str, str]] = {
    StatementType.INSERT: ("add", "to"),
    StatementType.UPDATE: ("change", "in"),
    StatementType.DELETE: ("remove", "from"),
}


def _build_write_preview(result: PreviewResult, statement_type: StatementType) -> WritePreview:
    """
    Turn a PreviewResult into the API shape, summary line included.

    The summary is the whole point of this feature: it is the one field a
    user who cannot read SQL can act on, so it is built here once rather
    than left to each client to phrase differently.
    """
    verb, preposition = _PREVIEW_PHRASING.get(statement_type, ("affect", "in"))
    # Without the schema: "machines", not "public.machines".
    table = result.target_table.rsplit(".", 1)[-1] if result.target_table else None
    location = f" {preposition} {table}" if table else ""

    if result.error:
        summary = f"This statement would fail: {result.error}"
    elif result.unavailable_reason:
        summary = result.unavailable_reason
    elif result.rows_affected == 0:
        # Worth calling out plainly -- "nothing matched" usually means the
        # question was misunderstood, not that the work is done.
        summary = f"This would not {verb} any rows{location} — nothing matches."
    else:
        count = result.rows_affected or 0
        noun = "row" if count == 1 else "rows"
        summary = f"This will {verb} {count:,} {noun}{location}."

    return WritePreview(
        counted=result.counted,
        rows_affected=result.rows_affected,
        target_table=result.target_table,
        error=result.error,
        unavailable_reason=result.unavailable_reason,
        summary=summary,
    )
