import httpx2 as httpx

from app.ai.providers.base import BaseLLMProvider, ProviderResponse

DEFAULT_TIMEOUT_SECONDS = 30.0


class LLMProviderCallError(Exception):
    """Raised when the HTTP call to an LLM backend fails or returns an error status."""


class OpenAICompatibleProvider(BaseLLMProvider):
    """
    Speaks the OpenAI chat-completions HTTP schema (POST {base_url}/chat/completions).

    This is the primary, real implementation: OpenAI's own hosted API uses
    this exact schema, and so do Ollama, LM Studio, vLLM, LiteLLM, and
    LocalAI when run in OpenAI-compatible mode -- point `base_url` at any of
    them and this works unchanged. `OpenAIProvider` is a thin subclass that
    just pins the default base_url to OpenAI's hosted endpoint.
    """

    DEFAULT_BASE_URL = "https://api.openai.com/v1"

    def complete(self, *, system: str, user: str) -> ProviderResponse:
        base_url = (self.config.base_url or self.DEFAULT_BASE_URL).rstrip("/")

        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"

        payload = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
        }

        try:
            response = httpx.post(
                f"{base_url}/chat/completions",
                json=payload,
                headers=headers,
                timeout=DEFAULT_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise LLMProviderCallError(f"Call to LLM provider failed: {exc}") from exc

        body = response.json()

        try:
            choice = body["choices"][0]
            content = choice["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderCallError(
                f"LLM provider returned an unexpected response shape: {exc}"
            ) from exc

        return ProviderResponse(raw_content=content, model=body.get("model", self.config.model))
