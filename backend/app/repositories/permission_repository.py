from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.permission import Permission


class PermissionRepository:
    """
    Read-only data access for Permission.

    Permissions are seeded via migration alongside the code that enforces
    them, not created through the API -- there is intentionally no create,
    update, or delete here.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_code(self, code: str) -> Permission | None:
        stmt = select(Permission).where(Permission.code == code)
        return self.db.scalar(stmt)

    def get_many_by_codes(self, codes: list[str]) -> list[Permission]:
        stmt = select(Permission).where(Permission.code.in_(codes))
        return list(self.db.scalars(stmt))

    def list_all(self) -> list[Permission]:
        stmt = select(Permission).order_by(Permission.code)
        return list(self.db.scalars(stmt))
