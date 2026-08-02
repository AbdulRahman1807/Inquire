from app.auth.hashing import hash_password, verify_password
from app.auth.tokens import create_access_token
from app.models.user import User
from app.repositories.role_repository import RoleRepository
from app.repositories.user_repository import UserRepository
from app.schemas.user import UserCreate
from app.services.exceptions import EmailAlreadyRegisteredError, InvalidCredentialsError

DEFAULT_ROLE_NAME = "member"

# A hash with no real corresponding password. Verified against on every
# authenticate() call for an unknown email so that path costs the same as
# a known-email/wrong-password path -- otherwise an unknown email
# short-circuits before the (comparatively slow) Argon2 verify runs, and
# the response-time difference lets an attacker enumerate registered
# emails by timing /auth/login.
_DUMMY_PASSWORD_HASH = hash_password("not-a-real-password-used-only-for-timing-safety")


class AuthService:
    """Business rules for registration and login. Framework-agnostic."""

    def __init__(self, user_repository: UserRepository, role_repository: RoleRepository) -> None:
        self.user_repository = user_repository
        self.role_repository = role_repository

    def register(self, data: UserCreate) -> User:
        if self.user_repository.get_by_email(data.email) is not None:
            raise EmailAlreadyRegisteredError(f"Email '{data.email}' is already registered")

        user = self.user_repository.create(
            email=data.email,
            full_name=data.full_name,
            password_hash=hash_password(data.password),
        )

        # Every new user gets the least-privilege "member" role, seeded by
        # migration. If it's missing (e.g. migration not yet applied), fail
        # open on registration but leave the user with zero permissions
        # rather than blocking sign-up on an RBAC seeding issue.
        default_role = self.role_repository.get_by_name(DEFAULT_ROLE_NAME)
        if default_role is not None:
            self.role_repository.assign_role_to_user(user, default_role)

        return user

    def authenticate(self, *, email: str, password: str) -> User:
        user = self.user_repository.get_by_email(email)
        hash_to_check = user.password_hash if user is not None else _DUMMY_PASSWORD_HASH
        password_is_valid = verify_password(password, hash_to_check)

        if user is None or not password_is_valid:
            raise InvalidCredentialsError("Incorrect email or password")

        if not user.is_active:
            raise InvalidCredentialsError("User account is inactive")

        return user

    def issue_access_token(self, user: User) -> str:
        return create_access_token(subject=user.id)