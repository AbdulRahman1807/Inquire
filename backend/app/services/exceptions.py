"""Domain-level exceptions raised by the service layer.

These are framework-agnostic (no HTTPException here) -- the API layer
(routers/deps) is responsible for translating them into HTTP responses.
"""


class EmailAlreadyRegisteredError(Exception):
    """Raised when registering with an email that already has an account."""


class InvalidCredentialsError(Exception):
    """Raised on login when the email/password pair does not authenticate."""


class UserNotFoundError(Exception):
    """Raised when a referenced user id does not exist."""


class RoleNotFoundError(Exception):
    """Raised when a referenced role id/name does not exist."""


class TableNotFoundError(Exception):
    """Raised when granting access to, or describing, a table the connection does not have."""


class RoleAlreadyExistsError(Exception):
    """Raised when creating a role whose name is already taken."""


class PermissionNotFoundError(Exception):
    """Raised when a role references a permission code that does not exist."""


class SystemRoleImmutableError(Exception):
    """Raised when attempting to rename or delete a built-in system role."""


class DatabaseConnectionNotFoundError(Exception):
    """Raised when a referenced database connection id does not exist."""


class DatabaseConnectionAlreadyExistsError(Exception):
    """Raised when creating a database connection whose name is already taken."""


class DatabaseConnectionAccessDeniedError(Exception):
    """Raised when a non-owner, non-superuser tries to access someone else's connection."""


class DatabaseUnreachableError(Exception):
    """
    Raised when a supported target database could not be contacted.

    Distinct from UnsupportedDialectError, which means "we do not speak this
    database". This means "we do speak it, and it did not answer" -- an
    outage, wrong host or port, firewall, or bad credentials. The caller can
    act on that; a 500 would tell them the fault was ours.

    The message deliberately carries host and port but never the exception's
    own string, which on a connection failure includes the DSN and therefore
    the password.
    """


#: Re-exported, not redefined. The supported-database list belongs to
#: app/runtime/dialects, and having a second class of the same name here
#: would let the connector layer and the execution layer disagree about
#: what "supported" means. Route handlers importing it from this module
#: keep working unchanged.
from app.runtime.exceptions import UnsupportedDialectError  # noqa: E402, F401


class SchemaSnapshotNotFoundError(Exception):
    """Raised when a connection has never been refreshed, so no snapshot exists yet."""


class ConversationNotFoundError(Exception):
    """Raised when a referenced conversation id does not exist."""


class ConversationAccessDeniedError(Exception):
    """Raised when a non-owner, non-superuser tries to access someone else's conversation."""


class LLMProviderNotFoundError(Exception):
    """Raised when a referenced LLM provider id does not exist."""


class LLMProviderAlreadyExistsError(Exception):
    """Raised when creating an LLM provider whose name is already taken."""


class NoActiveLLMProviderError(Exception):
    """Raised when /ai/chat is called but no LLM provider is configured as active."""


class UnsupportedProviderTypeError(Exception):
    """Raised when a provider has not been implemented yet for a given provider_type."""


class ConversationConnectionMismatchError(Exception):
    """Raised when a chat request's connection_id doesn't match the given conversation's own connection."""


#: What the person asking sees. The reason itself goes to the audit log.
GENERATION_FAILED_REPLY = "Something went wrong while answering that. Please try again."


class SQLGenerationFailedError(Exception):
    """
    Raised when SQL generation fails for a reason outside the caller's
    control (the LLM call itself failed, or its response didn't match the
    expected format) -- wraps app.ai.providers/generation-level errors so
    the router only ever needs to import from this one module.
    """


class MessageNotFoundError(Exception):
    """Raised when a referenced chat message id does not exist."""


class MessageAlreadyExecutedError(Exception):
    """Raised when confirming a message whose generated SQL has already run once."""


class MessageHasNoGeneratedSQLError(Exception):
    """Raised when confirming a message that never produced a SQL statement."""


class RepairScopeViolationError(Exception):
    """
    Raised when self-correction produces a statement that isn't the type it
    was allowed to produce.

    Self-correction is only ever applied to a failed SELECT, and its output
    must be a SELECT too. A model handed `SELECT * FROM ordrs` and the error
    `relation "ordrs" does not exist` can answer with a CREATE TABLE, and
    that statement would arrive here already past the point where the user
    was asked to confirm anything -- the first attempt was a SELECT, so no
    confirmation was ever required. This exception is what stops it, and it
    is caught internally rather than surfaced: the caller sees the original
    database error, which is the honest answer to what they asked.
    """
