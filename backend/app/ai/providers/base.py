"""
LLM provider abstraction.

BaseLLMProvider has exactly one job: send a built prompt to an LLM backend
and return its raw text response. Parsing that raw text into SQL +
explanation is a cross-provider concern handled once, centrally, by
app.ai.generation.response_parser -- not duplicated in every provider.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class LLMProviderConfig:
    model: str
    api_key: str | None = None
    base_url: str | None = None


@dataclass
class ProviderResponse:
    raw_content: str
    model: str


class BaseLLMProvider(ABC):
    """Contract every supported LLM backend must fulfil."""

    def __init__(self, config: LLMProviderConfig) -> None:
        self.config = config

    @abstractmethod
    def complete(self, *, system: str, user: str) -> ProviderResponse: ...
