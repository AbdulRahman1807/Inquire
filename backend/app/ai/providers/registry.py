from app.ai.providers.anthropic import AnthropicProvider
from app.ai.providers.base import BaseLLMProvider, LLMProviderConfig
from app.ai.providers.google import GoogleProvider
from app.ai.providers.openai import OpenAIProvider
from app.ai.providers.openai_compatible import OpenAICompatibleProvider
from app.models.llm_provider import LLMProviderType

_PROVIDER_CLASSES: dict[LLMProviderType, type[BaseLLMProvider]] = {
    LLMProviderType.OPENAI: OpenAIProvider,
    LLMProviderType.OPENAI_COMPATIBLE: OpenAICompatibleProvider,
    LLMProviderType.ANTHROPIC: AnthropicProvider,
    LLMProviderType.GOOGLE: GoogleProvider,
}


def get_provider(provider_type: LLMProviderType, config: LLMProviderConfig) -> BaseLLMProvider:
    provider_class = _PROVIDER_CLASSES.get(provider_type)
    if provider_class is None:
        raise NotImplementedError(f"No provider implemented for type '{provider_type.value}'")
    return provider_class(config)
