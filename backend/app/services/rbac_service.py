from uuid import UUID

from app.models.permission import Permission
from app.models.role import Role
from app.models.user import User
from app.repositories.permission_repository import PermissionRepository
from app.repositories.role_repository import RoleRepository
from app.repositories.user_repository import UserRepository
from app.services.exceptions import (
    PermissionNotFoundError,
    RoleAlreadyExistsError,
    RoleNotFoundError,
    SystemRoleImmutableError,
    UserNotFoundError,
)


class RBACService:
    """Business rules for roles, permissions, and role assignment."""

    def __init__(
        self,
        role_repository: RoleRepository,
        permission_repository: PermissionRepository,
        user_repository: UserRepository,
    ) -> None:
        self.role_repository = role_repository
        self.permission_repository = permission_repository
        self.user_repository = user_repository

    # -- permissions (read-only; defined in code, seeded via migration) --

    def list_permissions(self) -> list[Permission]:
        return self.permission_repository.list_all()

    # -- roles -------------------------------------------------------------

    def list_roles(self) -> list[Role]:
        return self.role_repository.list_all()

    def get_role(self, role_id: UUID) -> Role:
        role = self.role_repository.get_by_id(role_id)
        if role is None:
            raise RoleNotFoundError(f"Role '{role_id}' not found")
        return role

    def create_role(self, *, name: str, description: str, permission_codes: list[str]) -> Role:
        if self.role_repository.get_by_name(name) is not None:
            raise RoleAlreadyExistsError(f"Role '{name}' already exists")

        permissions = self._resolve_permissions(permission_codes)
        return self.role_repository.create(name=name, description=description, permissions=permissions)

    def update_role(
        self,
        role_id: UUID,
        *,
        description: str | None = None,
        permission_codes: list[str] | None = None,
    ) -> Role:
        role = self.get_role(role_id)

        permissions = (
            self._resolve_permissions(permission_codes) if permission_codes is not None else None
        )
        return self.role_repository.update(role, description=description, permissions=permissions)

    def delete_role(self, role_id: UUID) -> None:
        role = self.get_role(role_id)
        if role.is_system:
            raise SystemRoleImmutableError(
                f"Role '{role.name}' is a system role and cannot be deleted"
            )
        self.role_repository.delete(role)

    # -- assignment --------------------------------------------------------

    def assign_role_to_user(self, *, user_id: UUID, role_id: UUID) -> User:
        user = self._get_user(user_id)
        role = self.get_role(role_id)
        self.role_repository.assign_role_to_user(user, role)
        return user

    def revoke_role_from_user(self, *, user_id: UUID, role_id: UUID) -> User:
        user = self._get_user(user_id)
        role = self.get_role(role_id)
        self.role_repository.revoke_role_from_user(user, role)
        return user

    # -- checks --------------------------------------------------------------

    @staticmethod
    def user_has_permission(user: User, code: str) -> bool:
        # is_superuser is a break-glass bypass from Phase 1, kept independent
        # of RBAC so misconfigured roles can never lock every admin out.
        if user.is_superuser:
            return True
        return any(permission.code == code for role in user.roles for permission in role.permissions)

    def get_all_permission_codes(self, user: User) -> set[str]:
        """
        The full set of permission codes granted to a user.

        Superusers get every code that exists (the same break-glass bypass
        as user_has_permission, just expanded to a set); everyone else gets
        the union of codes across their roles.
        """
        if user.is_superuser:
            return {permission.code for permission in self.permission_repository.list_all()}
        return {permission.code for role in user.roles for permission in role.permissions}

    # -- internal ------------------------------------------------------------

    def _get_user(self, user_id: UUID) -> User:
        user = self.user_repository.get_by_id(user_id)
        if user is None:
            raise UserNotFoundError(f"User '{user_id}' not found")
        return user

    def _resolve_permissions(self, codes: list[str]) -> list[Permission]:
        if not codes:
            return []

        permissions = self.permission_repository.get_many_by_codes(codes)
        missing = set(codes) - {permission.code for permission in permissions}
        if missing:
            raise PermissionNotFoundError(f"Unknown permission code(s): {', '.join(sorted(missing))}")

        return permissions
