from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.permission import Permission
from app.models.role import Role
from app.models.user import User


class RoleRepository:
    """Data access for Role, and for the Role<->Permission / User<->Role associations."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, role_id: UUID) -> Role | None:
        return self.db.get(Role, role_id)

    def get_by_name(self, name: str) -> Role | None:
        stmt = select(Role).where(Role.name == name)
        return self.db.scalar(stmt)

    def list_all(self) -> list[Role]:
        stmt = select(Role).order_by(Role.name)
        return list(self.db.scalars(stmt))

    def create(self, *, name: str, description: str, permissions: list[Permission]) -> Role:
        role = Role(name=name, description=description, permissions=permissions)
        self.db.add(role)
        self.db.commit()
        self.db.refresh(role)
        return role

    def update(
        self,
        role: Role,
        *,
        description: str | None = None,
        permissions: list[Permission] | None = None,
    ) -> Role:
        if description is not None:
            role.description = description
        if permissions is not None:
            role.permissions = permissions
        self.db.commit()
        self.db.refresh(role)
        return role

    def delete(self, role: Role) -> None:
        self.db.delete(role)
        self.db.commit()

    def assign_role_to_user(self, user: User, role: Role) -> None:
        if role not in user.roles:
            user.roles.append(role)
            self.db.commit()

    def revoke_role_from_user(self, user: User, role: Role) -> None:
        if role in user.roles:
            user.roles.remove(role)
            self.db.commit()
