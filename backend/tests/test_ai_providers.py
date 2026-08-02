"""
Provider registry, selection, and the OpenAICompatibleProvider's real HTTP
call -- against fake_llm_server (a real local HTTP server), not a mock.
"""

import json

import pytest

from app.ai.providers.anthropic import AnthropicProvider
from app.ai.providers.base import LLMProviderConfig, ProviderResponse
from app.ai.providers.google import GoogleProvider
from app.ai.providers.openai import OpenAIProvider
from app.ai.providers.openai_compatible import LLMProviderCallError, OpenAICompatibleProvider
from app.ai.providers.registry import get_provider
from app.models.llm_provider import LLMProviderType


class TestRegistry:
    def test_returns_correct_class_per_type(self):
        assert isinstance(
            get_provider(LLMProviderType.OPENAI_COMPATIBLE, LLMProviderConfig(model="m")),
            OpenAICompatibleProvider,
        )
        assert isinstance(
            get_provider(LLMProviderType.OPENAI, LLMProviderConfig(model="m")), OpenAIProvider
        )
        assert isinstance(
            get_provider(LLMProviderType.ANTHROPIC, LLMProviderConfig(model="m")), AnthropicProvider
        )
        assert isinstance(
            get_provider(LLMProviderType.GOOGLE, LLMProviderConfig(model="m")), GoogleProvider
        )

    def test_stub_providers_raise_not_implemented_when_called(self):
        for provider_type in (LLMProviderType.ANTHROPIC, LLMProviderType.GOOGLE):
            provider = get_provider(provider_type, LLMProviderConfig(model="m"))
            with pytest.raises(NotImplementedError):
                provider.complete(system="s", user="u")


class TestOpenAICompatibleProvider:
    def test_real_http_round_trip_returns_content_and_model(self, fake_llm_server):
        fake_llm_server["state"].response_content = json.dumps(
            {"sql": "SELECT 1;", "explanation": "test"}
        )
        fake_llm_server["state"].model_name = "llama3-8b"

        provider = OpenAICompatibleProvider(
            LLMProviderConfig(model="llama3", base_url=fake_llm_server["base_url"])
        )
        response = provider.complete(system="system prompt", user="user prompt")

        assert isinstance(response, ProviderResponse)
        assert response.model == "llama3-8b"
        assert json.loads(response.raw_content) == {"sql": "SELECT 1;", "explanation": "test"}

    def test_sends_system_and_user_messages_and_model(self, fake_llm_server):
        provider = OpenAICompatibleProvider(
            LLMProviderConfig(model="llama3", base_url=fake_llm_server["base_url"])
        )
        provider.complete(system="SYSTEM TEXT", user="USER TEXT")

        sent = fake_llm_server["state"].last_request_body
        assert sent["model"] == "llama3"
        assert sent["messages"] == [
            {"role": "system", "content": "SYSTEM TEXT"},
            {"role": "user", "content": "USER TEXT"},
        ]

    def test_sends_authorization_header_when_api_key_present(self, fake_llm_server):
        provider = OpenAICompatibleProvider(
            LLMProviderConfig(model="m", base_url=fake_llm_server["base_url"], api_key="secret-key-123")
        )
        # We can't easily read headers back from BaseHTTPRequestHandler in this
        # fixture, but we CAN assert the call succeeds with a key set (i.e. no
        # exception constructing/sending the Authorization header).
        response = provider.complete(system="s", user="u")
        assert response.raw_content

    def test_no_api_key_omits_authorization_header_without_error(self, fake_llm_server):
        provider = OpenAICompatibleProvider(
            LLMProviderConfig(model="m", base_url=fake_llm_server["base_url"], api_key=None)
        )
        response = provider.complete(system="s", user="u")
        assert response.raw_content

    def test_unreachable_base_url_raises_llm_provider_call_error(self):
        provider = OpenAICompatibleProvider(
            LLMProviderConfig(model="m", base_url="http://127.0.0.1:1/v1")  # nothing listens on port 1
        )
        with pytest.raises(LLMProviderCallError):
            provider.complete(system="s", user="u")

    def test_non_2xx_status_raises_llm_provider_call_error(self, fake_llm_server):
        fake_llm_server["state"].status_code = 500
        provider = OpenAICompatibleProvider(
            LLMProviderConfig(model="m", base_url=fake_llm_server["base_url"])
        )
        with pytest.raises(LLMProviderCallError):
            provider.complete(system="s", user="u")
