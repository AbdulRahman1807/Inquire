"""
One-time initial-administrator bootstrap.

Deliberately NOT "first registered user becomes admin" -- in an enterprise
self-hosted deployment that's non-deterministic (whichever employee happens
to hit /auth/register first silently becomes the administrator). Instead,
the very first admin is created from explicit deployment-time configuration,
checked once at startup:

    Any superuser exists?
        Yes -> continue (permanent no-op from here on)
        No  -> FIRST_SUPERUSER_* env vars all present?
                   No  -> continue (no bootstrap, no config given)
                   Yes -> create the superuser, assign the "admin" role, log it

This never runs again once any superuser exists, so changing or removing the
env vars after the first successful run has no effect.
"""

import logging

from sqlalchemy.orm import Session

from app.auth.hashing import hash_password
from app.core.config import settings
from app.repositories.role_repository import RoleRepository
from app.repositories.user_repository import UserRepository

logger = logging.getLogger(__name__)

ADMIN_ROLE_NAME = "admin"


def bootstrap_first_superuser(db: Session) -> None:
    user_repository = UserRepository(db)

    if user_repository.exists_superuser():
        logger.info("Superuser already exists.")
        logger.info("Skipping bootstrap.")
        return

    logger.info("No superuser found.")

    email = settings.first_superuser_email
    password = settings.first_superuser_password
    name = settings.first_superuser_name

    if not (email and password and name):
        logger.info("Bootstrap environment variables not set; skipping.")
        return

    # Never log the password -- only the email identifies who was created.
    logger.info("Bootstrapping initial administrator: %s", email)

    user = user_repository.create(
        email=email,
        full_name=name,
        password_hash=hash_password(password),
        is_superuser=True,
    )

    role_repository = RoleRepository(db)
    admin_role = role_repository.get_by_name(ADMIN_ROLE_NAME)
    if admin_role is not None:
        role_repository.assign_role_to_user(user, admin_role)

    logger.info("Initial administrator created successfully.")
