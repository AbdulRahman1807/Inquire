from uuid import UUID

from app.models.database_connection import DatabaseConnection
from app.models.role_table_access import ALL_TABLES
from app.models.user import User
from app.repositories.database_connection_repository import DatabaseConnectionRepository
from app.repositories.role_repository import RoleRepository
from app.repositories.role_table_access_repository import RoleTableAccessRepository
from app.repositories.schema_snapshot_repository import SchemaSnapshotRepository
from app.runtime.classifier import StatementType
from app.runtime.exceptions import TableAccessDeniedError
from app.runtime.table_access import TableRef, UncheckableSQLError, tables_touched
from app.schemas.role import TableAccess, TableName
from app.services.exceptions import (
    DatabaseConnectionNotFoundError,
    RoleNotFoundError,
    TableNotFoundError,
)

_ALL = (ALL_TABLES, ALL_TABLES)


class TableAccessService:
    """
    Which tables each role may use on each connection, and the check that a
    statement stays within them.

    A user may use a table if any of their roles was given it. Superusers may
    use every table, the same break-glass rule as RBACService. Nobody else
    has any access until it is granted.
    """

    def __init__(
        self,
        access_repository: RoleTableAccessRepository,
        role_repository: RoleRepository,
        connection_repository: DatabaseConnectionRepository,
        snapshot_repository: SchemaSnapshotRepository,
    ) -> None:
        self.access_repository = access_repository
        self.role_repository = role_repository
        self.connection_repository = connection_repository
        self.snapshot_repository = snapshot_repository

    # -- administration ------------------------------------------------------

    def get_access(self, role_id: UUID, connection_id: UUID) -> TableAccess:
        self._require_role_and_connection(role_id, connection_id)
        granted = self._granted([role_id], connection_id)
        if _ALL in granted:
            return TableAccess(all_tables=True)
        return TableAccess(
            tables=[TableName(schema_name=s, table_name=t) for s, t in sorted(granted)]
        )

    def set_access(self, role_id: UUID, connection_id: UUID, access: TableAccess) -> TableAccess:
        self._require_role_and_connection(role_id, connection_id)
        if access.all_tables:
            tables = {_ALL}
        else:
            tables = {(t.schema_name, t.table_name) for t in access.tables}
            # A table dropped since it was granted may stay in the list;
            # otherwise the role could not be edited until it was removed.
            known = self._known_tables(connection_id) | self._granted([role_id], connection_id)
            unknown = tables - (known - {_ALL})
            if unknown:
                names = ", ".join(sorted(f"{s}.{t}" for s, t in unknown))
                raise TableNotFoundError(f"Unknown table(s): {names}")
        self.access_repository.replace(role_id, connection_id, tables)
        return self.get_access(role_id, connection_id)

    # -- the check -------------------------------------------------------------

    def allowed_tables(self, user: User, connection_id: UUID) -> set[tuple[str, str]] | None:
        """The (schema, table) pairs *user* may use, or None if there is no limit."""
        if user.is_superuser:
            return None
        granted = self._granted([role.id for role in user.roles], connection_id)
        return None if _ALL in granted else granted

    def check(
        self,
        user: User,
        connection: DatabaseConnection,
        *,
        sql: str,
        statement_type: StatementType,
    ) -> None:
        """Raises TableAccessDeniedError unless *user* may use every table in *sql*."""
        granted = self.allowed_tables(user, connection.id)
        if granted is None:
            return

        # Renaming a table, or making a view or copy of one, would get around
        # a list of names.
        if statement_type is StatementType.DDL:
            raise TableAccessDeniedError(
                "Changing the database structure needs access to all tables on this "
                "connection. Ask an administrator if you need access.",
                required="tables:*",
            )

        try:
            touched = tables_touched(sql, connection.dialect)
        except UncheckableSQLError as exc:
            raise TableAccessDeniedError(
                f"This query was not run because we can't confirm which tables it uses: {exc}. "
                "Try asking in a different way.",
                required="tables:*",
            ) from exc

        denied = sorted(str(ref) for ref in touched if not self._allows(granted, ref, connection.id))
        if denied:
            raise TableAccessDeniedError(
                f"You don't have access to {', '.join(denied)}. "
                "Ask an administrator if you need access.",
                required=f"tables:{','.join(denied)}",
            )

    def _allows(self, granted: set[tuple[str, str]], ref: TableRef, connection_id: UUID) -> bool:
        if ref.schema is not None:
            return (ref.schema, ref.name) in granted
        # Without a schema the database picks one, by settings we can't see
        # from here. So every table of that name has to be granted.
        same_name = {t for t in self._known_tables(connection_id) | granted if t[1] == ref.name}
        return bool(same_name) and same_name <= granted

    # -- internal --------------------------------------------------------------

    def _granted(self, role_ids: list[UUID], connection_id: UUID) -> set[tuple[str, str]]:
        rows = self.access_repository.list_for_roles(role_ids, connection_id)
        return {(row.schema_name, row.table_name) for row in rows}

    def _known_tables(self, connection_id: UUID) -> set[tuple[str, str]]:
        """Every table and view in the latest schema snapshot."""
        snapshot = self.snapshot_repository.get_latest(connection_id)
        if snapshot is None:
            return set()
        return {
            (schema.name, item.name)
            for schema in snapshot.schemas
            for item in [*schema.tables, *schema.views]
        }

    def _require_role_and_connection(self, role_id: UUID, connection_id: UUID) -> None:
        if self.role_repository.get_by_id(role_id) is None:
            raise RoleNotFoundError(f"Role '{role_id}' not found")
        if self.connection_repository.get_by_id(connection_id) is None:
            raise DatabaseConnectionNotFoundError(f"Database connection '{connection_id}' not found")
