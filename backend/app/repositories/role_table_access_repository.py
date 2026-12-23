from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.role_table_access import RoleTableAccess


class RoleTableAccessRepository:
    """Data access for RoleTableAccess."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_for_roles(self, role_ids: list[UUID], connection_id: UUID) -> list[RoleTableAccess]:
        stmt = (
            select(RoleTableAccess)
            .where(
                RoleTableAccess.role_id.in_(role_ids),
                RoleTableAccess.connection_id == connection_id,
            )
            .order_by(RoleTableAccess.schema_name, RoleTableAccess.table_name)
        )
        return list(self.db.scalars(stmt))

    def replace(
        self, role_id: UUID, connection_id: UUID, tables: set[tuple[str, str]]
    ) -> None:
        """Make *tables* the role's whole list for this connection."""
        self.db.execute(
            delete(RoleTableAccess).where(
                RoleTableAccess.role_id == role_id,
                RoleTableAccess.connection_id == connection_id,
            )
        )
        self.db.add_all(
            RoleTableAccess(
                role_id=role_id, connection_id=connection_id, schema_name=schema, table_name=name
            )
            for schema, name in sorted(tables)
        )
        self.db.commit()
