from app.models.database_connection import DatabaseConnection
from app.models.user import User
from app.services.exceptions import DatabaseConnectionAccessDeniedError


def authorize_connection_access(connection: DatabaseConnection, current_user: User) -> None:
    """
    Ownership check shared by every service that operates on a specific
    DatabaseConnection (DatabaseConnectionService, MetadataService, ...): a
    non-superuser may only touch connections they own. Superusers (the
    Phase 1 break-glass flag) bypass this, independent of RBAC.
    """
    if current_user.is_superuser:
        return
    if connection.owner_id != current_user.id:
        raise DatabaseConnectionAccessDeniedError("You do not have access to this database connection")
