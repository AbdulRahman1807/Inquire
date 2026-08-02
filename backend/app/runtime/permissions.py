"""
app/runtime/permissions.py

Runtime permission checker.

This module is intentionally decoupled from the RBAC service and all
authentication infrastructure. It receives a plain Python ``set[str]``
of already-resolved permission codes and checks whether the required
code for the given statement type is present.

The RBAC system (which role has which permission, whether a user has a role)
is the responsibility of the upstream service/route layer. This class only
answers "given this set of permissions, can this statement type execute?".
"""

from app.runtime.classifier import StatementType
from app.runtime.exceptions import InsufficientRuntimePermissionsError

# ---------------------------------------------------------------------------
# Permission code constants
# ---------------------------------------------------------------------------

#: Blanket/legacy permission: grants execution of ALL statement types
#: (SELECT, INSERT, UPDATE, DELETE) via POST /connections/{id}/execute.
#: Also still accepted as a superset by the per-verb check below, so
#: existing roles that only have this keep working unchanged.
PERMISSION_EXECUTE = "execution:execute"

#: Per-verb permissions -- grant one of these instead of PERMISSION_EXECUTE
#: to scope a role down to specific statement types (e.g. a read-only
#: "plant floor viewer" role gets only PERMISSION_SELECT).
PERMISSION_SELECT = "execution:select"
PERMISSION_INSERT = "execution:insert"
PERMISSION_UPDATE = "execution:update"
PERMISSION_DELETE = "execution:delete"

#: Schema-mutating statements (CREATE, ALTER, DROP, TRUNCATE, GRANT, REVOKE,
#: ...). Deliberately its own, separate permission rather than lumped in with
#: the DML verbs above -- DDL is a different risk category (irreversible,
#: can cascade, and in some dialects auto-commits with no rollback), so a
#: role granted execution:insert/update/delete does NOT get DDL for free.
#: Only the blanket execution:execute (admin) grants it by default.
PERMISSION_DDL = "execution:ddl"

#: Required to POST /connections/{id}/explain
PERMISSION_EXPLAIN = "execution:explain"

#: Required to GET /connections/{id}/history
PERMISSION_HISTORY = "execution:history"

#: Required to GET /executions/{id}
PERMISSION_READ = "execution:read"

# All runtime permission codes for documentation / seeding purposes.
ALL_RUNTIME_PERMISSIONS: frozenset[str] = frozenset(
    {
        PERMISSION_EXECUTE,
        PERMISSION_SELECT,
        PERMISSION_INSERT,
        PERMISSION_UPDATE,
        PERMISSION_DELETE,
        PERMISSION_DDL,
        PERMISSION_EXPLAIN,
        PERMISSION_HISTORY,
        PERMISSION_READ,
    }
)

# Each DML statement type maps to its own permission, so a role can be
# scoped to e.g. read-only access. PERMISSION_EXECUTE is still accepted as
# a superset of all four (see RuntimePermissionChecker.check) for roles
# that want full access without granting each verb individually.
_STATEMENT_PERMISSION_MAP: dict[StatementType, str] = {
    StatementType.SELECT: PERMISSION_SELECT,
    StatementType.INSERT: PERMISSION_INSERT,
    StatementType.UPDATE: PERMISSION_UPDATE,
    StatementType.DELETE: PERMISSION_DELETE,
    StatementType.DDL: PERMISSION_DDL,
}


class RuntimePermissionChecker:
    """
    Checks that a caller's granted permission set satisfies the requirement
    for a given statement type.

    Usage::

        checker = RuntimePermissionChecker()
        checker.check(StatementType.DELETE, granted={"execution:delete"})
        # → raises InsufficientRuntimePermissionsError if not satisfied

    The checker is stateless and thread-safe.
    """

    def check(self, statement_type: StatementType, granted: set[str]) -> None:
        """
        Assert that *granted* contains either the blanket PERMISSION_EXECUTE
        or the specific per-verb permission required for *statement_type*.

        Raises ``InsufficientRuntimePermissionsError`` if the check fails.
        Does nothing on success.
        """
        required = _STATEMENT_PERMISSION_MAP.get(statement_type)
        if required is None:
            # UNKNOWN — should have been blocked by the validator before
            # reaching the permission check. Reject defensively.
            raise InsufficientRuntimePermissionsError(
                required=PERMISSION_EXECUTE,
                granted=granted,
            )

        if PERMISSION_EXECUTE not in granted and required not in granted:
            raise InsufficientRuntimePermissionsError(
                required=required,
                granted=granted,
            )

    def check_explain(self, granted: set[str]) -> None:
        """Assert that *granted* contains the EXPLAIN permission."""
        if PERMISSION_EXPLAIN not in granted:
            raise InsufficientRuntimePermissionsError(
                required=PERMISSION_EXPLAIN,
                granted=granted,
            )

    def check_history(self, granted: set[str]) -> None:
        """Assert that *granted* contains the history-read permission."""
        if PERMISSION_HISTORY not in granted:
            raise InsufficientRuntimePermissionsError(
                required=PERMISSION_HISTORY,
                granted=granted,
            )

    def check_read(self, granted: set[str]) -> None:
        """Assert that *granted* contains the execution-read permission."""
        if PERMISSION_READ not in granted:
            raise InsufficientRuntimePermissionsError(
                required=PERMISSION_READ,
                granted=granted,
            )
