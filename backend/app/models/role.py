from sqlalchemy import Boolean, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models import ORMBase
from app.models.associations import role_permissions, user_roles
from app.models.permission import Permission


class Role(ORMBase):
    """
    A named, admin-manageable grouping of permissions.

    `is_system` marks built-in roles (e.g. "admin", "member") seeded by
    migration: they cannot be renamed or deleted via the API, though their
    permission set can still be adjusted. This protects against an admin
    accidentally deleting the role that grants role-management access; the
    `User.is_superuser` break-glass flag from Phase 1 is the recovery path
    if RBAC ever gets misconfigured to the point of lockout.
    """

    __tablename__ = "roles"

    name: Mapped[str] = mapped_column(
        String(100),
        unique=True,
        index=True,
        nullable=False,
    )

    description: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    is_system: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    permissions: Mapped[list[Permission]] = relationship(
        secondary=role_permissions,
        back_populates="roles",
        lazy="selectin",
    )

    users: Mapped[list["User"]] = relationship(  # noqa: F821
        secondary=user_roles,
        back_populates="roles",
    )
