from uuid import UUID

from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.services.exceptions import UserNotFoundError


class UserService:
    """Read access to user identities. Role/permission management lives in RBACService."""

    def __init__(self, user_repository: UserRepository) -> None:
        self.user_repository = user_repository

    def list_users(self, *, skip: int = 0, limit: int = 100) -> list[User]:
        return self.user_repository.list_all(skip=skip, limit=limit)

    def get_user(self, user_id: UUID) -> User:
        user = self.user_repository.get_by_id(user_id)
        if user is None:
            raise UserNotFoundError(f"User '{user_id}' not found")
        return user
