import enum

from sqlalchemy import Boolean, Enum, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models import ORMBase


class LLMProviderType(str, enum.Enum):
    OPENAI = "openai"
    OPENAI_COMPATIBLE = "openai_compatible"
    ANTHROPIC = "anthropic"
    GOOGLE = "google"


class LLMProvider(ORMBase):
    """
    A configured LLM backend. Platform/admin-managed infrastructure (like a
    connector registration), not owned by an individual user the way a
    DatabaseConnection is -- any authenticated user with `ai:chat` uses
    whichever provider is active.
    """

    __tablename__ = "llm_providers"

    name: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)

    provider_type: Mapped[LLMProviderType] = mapped_column(
        Enum(
            LLMProviderType,
            name="llm_provider_type",
            native_enum=True,
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
    )

    # Required for openai_compatible (points at Ollama/LM Studio/vLLM/etc.);
    # None means "use the provider's default hosted endpoint".
    base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    model: Mapped[str] = mapped_column(String(255), nullable=False)

    # Nullable: local providers (Ollama, LM Studio) commonly need no key.
    encrypted_api_key: Mapped[str | None] = mapped_column(String, nullable=True)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
