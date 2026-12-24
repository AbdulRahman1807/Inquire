from uuid import UUID

from sqlalchemy.orm import object_session

from app.models.role_table_access import ALL_TABLES, RoleTableAccess


def grant_tables(user, connection_id, *tables: tuple[str, str]) -> None:
    """Give *user*'s roles the named (schema, table) pairs, or every table if none are named."""
    db = object_session(user)
    db.add_all(
        RoleTableAccess(
            role_id=role.id,
            connection_id=UUID(str(connection_id)),
            schema_name=schema,
            table_name=name,
        )
        for role in user.roles
        for schema, name in (tables or [(ALL_TABLES, ALL_TABLES)])
    )
    db.commit()
