"""
app/api/routes/execution.py

HTTP routes for the SQL Runtime subsystem.

Endpoints:
  POST /connections/{connection_id}/execute    — execute a validated SQL statement
  POST /connections/{connection_id}/explain    — run EXPLAIN [ANALYZE]
  GET  /connections/{connection_id}/history    — paginated execution history
  GET  /executions/{execution_id}              — fetch a single execution record

All routes:
  - Require authentication (JWT via get_current_user)
  - Resolve the caller's full permission set and pass it to the service
    so the RuntimePermissionChecker can work without RBAC coupling
  - Translate service/runtime exceptions to clean HTTP responses

Permission enforcement: explain/history/read are gated on a single fixed
permission code (via require_permission) since those actions don't vary by
statement type. execute is NOT gated that way -- its required permission
depends on the SQL's classified statement type, which isn't known until
service.execute_sql() runs, so it's gated on authentication only and the
RuntimePermissionChecker inside the service does the real enforcement.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user, get_execution_service, get_rbac_service, require_permission
from app.models.user import User
from app.schemas.execution import (
    ExecuteRequest,
    ExecutionResponse,
    ExplainRequest,
    QueryExecutionListResponse,
    QueryExecutionRead,
)
from app.services.execution_service import ExecutionNotFoundError, ExecutionService
from app.services.exceptions import DatabaseConnectionNotFoundError, MessageAlreadyExecutedError
from app.services.rbac_service import RBACService
from app.runtime.exceptions import (
    ConfirmationTokenError,
    ExecutionError,
    UnsupportedOperationError,
    ExecutionTimeoutError,
    LockContentionError,
    InsufficientRuntimePermissionsError,
    SQLValidationError,
)

router = APIRouter(tags=["execution"])


def _resolved_permissions(current_user: User, rbac_service: RBACService) -> set[str]:
    """Resolve the full permission set for the current user, via RBACService."""
    return rbac_service.get_all_permission_codes(current_user)


# ---------------------------------------------------------------------------
# Execute
# ---------------------------------------------------------------------------


@router.post(
    "/connections/{connection_id}/execute",
    response_model=ExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Execute a SQL statement",
    description=(
        "Execute a pre-generated SQL statement against the specified database connection. "
        "The SQL is validated, permission-checked, executed, and the result is returned "
        "in a standardised format. Every execution is recorded in the audit history.\n\n"
        "SELECT runs immediately. Anything destructive (INSERT/UPDATE/DELETE/DDL) does "
        "not: the first call returns HTTP 200 with status='confirmation_required' and a "
        "single-use token in `confirmation`, and the identical request must be resubmitted "
        "with `confirmation_token` set to actually execute. Tokens expire and are bound to "
        "the exact SQL, caller, and connection they were issued for."
    ),
)
def execute_sql(
    connection_id: UUID,
    body: ExecuteRequest,
    service: ExecutionService = Depends(get_execution_service),
    rbac_service: RBACService = Depends(get_rbac_service),
    current_user: User = Depends(get_current_user),
):
    # Deliberately gated on authentication only, not a fixed permission
    # code: the actual required permission depends on the SQL's statement
    # type (SELECT/INSERT/UPDATE/DELETE/DDL), which isn't known until the
    # service classifies it. Gating this route on the blanket
    # "execution:execute" permission would 403 a role scoped to e.g. only
    # execution:select before it ever reached the classifier -- the
    # per-verb RuntimePermissionChecker.check() call inside
    # service.execute_sql() (using the resolved permissions below) is the
    # real enforcement point.
    body.granted_permissions = _resolved_permissions(current_user, rbac_service)

    # Note there is no `pre_confirmed` passed here and no such field on
    # ExecuteRequest: the confirmation bypass used by the chat confirm flow
    # is an in-process argument with no HTTP surface, so a client cannot
    # assert its own confirmation.
    try:
        return service.execute_sql(connection_id, body, current_user=current_user)
    except DatabaseConnectionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ConfirmationTokenError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except SQLValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"message": "SQL validation failed", "errors": exc.errors},
        ) from exc
    except InsufficientRuntimePermissionsError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except MessageAlreadyExecutedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    # 409, not 400 or 500: the SQL was valid and the database is healthy;
    # another transaction simply held the rows. Retrying is the remedy,
    # which is what this status tells a client.
    except LockContentionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ExecutionTimeoutError as exc:
        raise HTTPException(status_code=status.HTTP_408_REQUEST_TIMEOUT, detail=str(exc)) from exc
    except ExecutionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Explain
# ---------------------------------------------------------------------------


@router.post(
    "/connections/{connection_id}/explain",
    response_model=ExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Explain a SQL statement",
    description=(
        "Run EXPLAIN [ANALYZE] on the provided SQL. "
        "Returns the database query planner's execution plan. "
        "When analyze=true, the query is actually executed, in read-only mode: "
        "a statement that would change data is refused."
    ),
)
def explain_sql(
    connection_id: UUID,
    body: ExplainRequest,
    service: ExecutionService = Depends(get_execution_service),
    rbac_service: RBACService = Depends(get_rbac_service),
    current_user: User = Depends(require_permission("execution:explain")),
):
    body.granted_permissions = _resolved_permissions(current_user, rbac_service)

    try:
        return service.explain_sql(connection_id, body, current_user=current_user)
    except DatabaseConnectionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SQLValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"message": "SQL validation failed", "errors": exc.errors},
        ) from exc
    except InsufficientRuntimePermissionsError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    # 501, not 400: the caller's SQL is fine, this database just has no
    # EXPLAIN form that can prefix a statement. Blaming their input would
    # send them rewriting a query that was never the problem.
    except UnsupportedOperationError as exc:
        raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail=str(exc)) from exc
    # 409, not 400 or 500: the SQL was valid and the database is healthy;
    # another transaction simply held the rows. Retrying is the remedy,
    # which is what this status tells a client.
    except LockContentionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ExecutionTimeoutError as exc:
        raise HTTPException(status_code=status.HTTP_408_REQUEST_TIMEOUT, detail=str(exc)) from exc
    except ExecutionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------


@router.get(
    "/connections/{connection_id}/history",
    response_model=QueryExecutionListResponse,
    summary="Get execution history for a connection",
)
def get_history(
    connection_id: UUID,
    limit: int = 50,
    offset: int = 0,
    service: ExecutionService = Depends(get_execution_service),
    rbac_service: RBACService = Depends(get_rbac_service),
    current_user: User = Depends(require_permission("execution:history")),
):
    granted = _resolved_permissions(current_user, rbac_service)
    try:
        return service.get_history(
            connection_id,
            current_user=current_user,
            granted_permissions=granted,
            limit=min(limit, 200),
            offset=offset,
        )
    except DatabaseConnectionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InsufficientRuntimePermissionsError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Single execution record
# ---------------------------------------------------------------------------


@router.get(
    "/executions/{execution_id}",
    response_model=QueryExecutionRead,
    summary="Fetch a single execution record",
)
def get_execution(
    execution_id: UUID,
    service: ExecutionService = Depends(get_execution_service),
    rbac_service: RBACService = Depends(get_rbac_service),
    current_user: User = Depends(require_permission("execution:read")),
):
    granted = _resolved_permissions(current_user, rbac_service)
    try:
        return service.get_execution(execution_id, granted_permissions=granted)
    except ExecutionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InsufficientRuntimePermissionsError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
