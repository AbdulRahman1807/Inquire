from app.ai.providers.base import BaseLLMProvider, ProviderResponse


class AnthropicProvider(BaseLLMProvider):
    """
    Stub. Anthropic's Messages API uses a different schema than OpenAI's
    (separate `system` parameter, different response envelope) -- implement
    with the `anthropic` SDK when this provider is actually needed.
    """

    def complete(self, *, system: str, user: str) -> ProviderResponse:
        raise NotImplementedError("AnthropicProvider is not yet implemented")
