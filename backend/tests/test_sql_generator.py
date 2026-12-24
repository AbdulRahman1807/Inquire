"""SQL generation flow: provider.complete() -> response_parser, orchestrated by generate_sql."""

import json

import pytest

from app.ai.generation.response_parser import ResponseParseError
from app.ai.generation.sql_generator import generate_sql
from app.ai.prompts.prompt_builder import BuiltPrompt
from app.ai.providers.base import BaseLLMProvider, ProviderResponse


class _FakeProvider(BaseLLMProvider):
    def __init__(self, raw_content: str, model: str = "fake-model"):
        super().__init__(config=None)
        self._raw_content = raw_content
        self._model = model

    def complete(self, *, system: str, user: str) -> ProviderResponse:
        return ProviderResponse(raw_content=self._raw_content, model=self._model)


def test_generate_sql_returns_parsed_result_and_metadata():
    provider = _FakeProvider(json.dumps({"sql": "SELECT 1;", "explanation": "test"}), model="gpt-4.1")
    prompt = BuiltPrompt(system="sys", user="usr")

    result = generate_sql(provider, prompt)

    assert result.sql == "SELECT 1;"
    assert result.explanation == "test"
    assert result.metadata["model"] == "gpt-4.1"
    assert result.metadata["raw_content"] == json.dumps({"sql": "SELECT 1;", "explanation": "test"})


def test_generate_sql_propagates_parse_error_on_garbage_response():
    provider = _FakeProvider('{"sql": "SELECT')
    prompt = BuiltPrompt(system="sys", user="usr")

    with pytest.raises(ResponseParseError):
        generate_sql(provider, prompt)


def test_generate_sql_handles_ambiguous_question_with_empty_sql():
    provider = _FakeProvider(
        json.dumps({"sql": "", "explanation": "This can't be answered from the given schema."})
    )
    prompt = BuiltPrompt(system="sys", user="usr")

    result = generate_sql(provider, prompt)

    assert result.sql == ""
    assert "can't be answered" in result.explanation
