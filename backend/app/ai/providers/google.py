from app.ai.providers.base import BaseLLMProvider, ProviderResponse


class GoogleProvider(BaseLLMProvider):
    """
    Stub. Gemini's API uses a different schema than OpenAI's -- implement
    with the `google-genai` SDK when this provider is actually needed.
    """

    def complete(self, *, system: str, user: str) -> ProviderResponse:
        raise NotImplementedError("GoogleProvider is not yet implemented")
