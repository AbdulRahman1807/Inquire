from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.llm_provider import LLMProviderType


class LLMProviderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    provider_type: LLMProviderType
    base_url: str | None = None
    model: str = Field(min_length=1, max_length=255)
    api_key: str | None = None
    is_active: bool = True


class LLMProviderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    base_url: str | None = None
    model: str | None = Field(default=None, min_length=1, max_length=255)
    api_key: str | None = None
    is_active: bool | None = None


class LLMProviderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    provider_type: LLMProviderType
    base_url: str | None
    model: str
    is_active: bool
    created_at: datetime
    updated_at: datetime
    # encrypted_api_key intentionally excluded -- never returned by any API.
