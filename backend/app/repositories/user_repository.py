from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User


class UserRepository:
    """Data access for the User model. No business logic lives here."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, user_id: UUID) -> User | None:
        return self.db.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email)
        return self.db.scalar(stmt)

    def list_all(self, *, skip: int = 0, limit: int = 100) -> list[User]:
        stmt = select(User).order_by(User.created_at).offset(skip).limit(limit)
        return list(self.db.scalars(stmt))

    def exists_superuser(self) -> bool:
        stmt = select(User.id).where(User.is_superuser.is_(True)).limit(1)
        return self.db.scalar(stmt) is not None

    def create(
        self,
        *,
        email: str,
        full_name: str,
        password_hash: str,
        is_superuser: bool = False,
    ) -> User:
        user = User(
            email=email,
            full_name=full_name,
            password_hash=password_hash,
            is_superuser=is_superuser,
        )
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user
