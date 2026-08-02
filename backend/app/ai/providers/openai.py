from app.ai.providers.openai_compatible import OpenAICompatibleProvider


class OpenAIProvider(OpenAICompatibleProvider):
    """
    OpenAI's own hosted API. This exists as a distinct provider_type purely
    for explicit configuration/registry naming -- the implementation is
    identical to OpenAICompatibleProvider since OpenAI's API *is* the schema
    "OpenAI-compatible" means.
    """
