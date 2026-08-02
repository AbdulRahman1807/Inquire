from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models import ORMBase
from app.models.associations import role_permissions


class Permission(ORMBase):
    """
    A fine-grained capability, e.g. "roles:write".

    Permissions are developer-defined: a permission only has meaning if some
    endpoint actually checks for it, so this table is seeded via migration
    and is read-only through the API. Roles (admin-manageable) are what group
    permissions into something a user can be granted.
    """

    __tablename__ = "permissions"

    code: Mapped[str] = mapped_column(
        String(100),
        unique=True,
        index=True,
        nullable=False,
    )

    description: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    roles: Mapped[list["Role"]] = relationship(  # noqa: F821
        secondary=role_permissions,
        back_populates="permissions",
    )
