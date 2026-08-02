from uuid import UUID

from app.ai.providers.base import BaseLLMProvider, LLMProviderConfig
from app.ai.providers.registry import get_provider
from app.core.encryption import decrypt, encrypt
from app.models.llm_provider import LLMProvider
from app.repositories.llm_provider_repository import LLMProviderRepository
from app.schemas.llm_provider import LLMProviderCreate, LLMProviderUpdate
from app.services.exceptions import (
    LLMProviderAlreadyExistsError,
    LLMProviderNotFoundError,
    NoActiveLLMProviderError,
    UnsupportedProviderTypeError,
)

_MUTABLE_FIELDS = ("base_url", "model", "is_active")


class LLMService:
    """Manages configured LLM providers (encrypted-at-rest credentials) and
    builds a runtime BaseLLMProvider instance from one."""

    def __init__(self, repository: LLMProviderRepository) -> None:
        self.repository = repository

    def create_provider(self, data: LLMProviderCreate) -> LLMProvider:
        if self.repository.get_by_name(data.name) is not None:
            raise LLMProviderAlreadyExistsError(f"LLM provider '{data.name}' already exists")

        provider = LLMProvider(
            name=data.name,
            provider_type=data.provider_type,
            base_url=data.base_url,
            model=data.model,
            encrypted_api_key=encrypt(data.api_key) if data.api_key else None,
            is_active=data.is_active,
        )
        return self.repository.create(provider)

    def list_providers(self) -> list[LLMProvider]:
        return self.repository.list_all()

    def get_provider(self, provider_id: UUID) -> LLMProvider:
        return self._get(provider_id)

    def update_provider(self, provider_id: UUID, data: LLMProviderUpdate) -> LLMProvider:
        provider = self._get(provider_id)

        if data.name is not None and data.name != provider.name:
            if self.repository.get_by_name(data.name) is not None:
                raise LLMProviderAlreadyExistsError(f"LLM provider '{data.name}' already exists")
            provider.name = data.name

        for field_name in _MUTABLE_FIELDS:
            value = getattr(data, field_name)
            if value is not None:
                setattr(provider, field_name, value)

        if data.api_key is not None:
            provider.encrypted_api_key = encrypt(data.api_key) if data.api_key else None

        return self.repository.save(provider)

    def delete_provider(self, provider_id: UUID) -> None:
        provider = self._get(provider_id)
        self.repository.delete(provider)

    def get_active_runtime_provider(self) -> tuple[LLMProvider, BaseLLMProvider]:
        """Returns the active LLMProvider row plus a ready-to-call runtime instance."""
        provider_row = self.repository.get_active()
        if provider_row is None:
            raise NoActiveLLMProviderError(
                "No active LLM provider configured. Ask an administrator to add one."
            )

        config = LLMProviderConfig(
            model=provider_row.model,
            api_key=decrypt(provider_row.encrypted_api_key) if provider_row.encrypted_api_key else None,
            base_url=provider_row.base_url,
        )

        try:
            runtime_provider = get_provider(provider_row.provider_type, config)
        except NotImplementedError as exc:
            raise UnsupportedProviderTypeError(str(exc)) from exc

        return provider_row, runtime_provider

    def _get(self, provider_id: UUID) -> LLMProvider:
        provider = self.repository.get_by_id(provider_id)
        if provider is None:
            raise LLMProviderNotFoundError(f"LLM provider '{provider_id}' not found")
        return provider
