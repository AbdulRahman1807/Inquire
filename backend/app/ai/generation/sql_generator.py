"""
Orchestrates: prompt -> provider -> parsed response. Everything before this
(context, prompt) and after (persistence) lives elsewhere -- this module's
only job is "given a built prompt and a provider, produce SQL + explanation."

Returns the canonical `app.schemas.sql_generation.SQLGenerationResult` --
the shared contract with the SQL Runtime -- rather than a locally-defined
type, so the two subsystems never drift apart.
"""

from app.ai.generation.response_parser import parse_llm_response
from app.ai.prompts.prompt_builder import BuiltPrompt
from app.ai.providers.base import BaseLLMProvider
from app.schemas.sql_generation import SQLGenerationResult


def generate_sql(provider: BaseLLMProvider, prompt: BuiltPrompt) -> SQLGenerationResult:
    response = provider.complete(system=prompt.system, user=prompt.user)
    parsed = parse_llm_response(response.raw_content)

    return SQLGenerationResult(
        sql=parsed.sql,
        explanation=parsed.explanation,
        metadata={"raw_content": response.raw_content, "model": response.model},
    )
