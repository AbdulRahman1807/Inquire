import email.utils
import random
import time

import httpx2 as httpx

from app.ai.providers.base import BaseLLMProvider, ProviderResponse
from app.core.config import settings

#: Status codes worth trying again. 429 is the provider asking us to slow
#: down; 5xx is the provider having a bad moment. Both are transient by
#: definition.
#:
#: Everything else is deliberately excluded. A 401 will be just as
#: unauthorised on the third attempt, a 400 just as malformed, and a 404
#: just as absent -- retrying them turns one fast, clear failure into three
#: slow ones, and against some providers repeated auth failures count
#: against the account.
_RETRYABLE_STATUS = frozenset({408, 409, 429, 500, 502, 503, 504})


class LLMProviderCallError(Exception):
    """Raised when the HTTP call to an LLM backend fails or returns an error status."""


def _retry_after_seconds(response) -> float | None:
    """
    The provider's own instruction about when to come back, if it gave one.

    Retry-After is either a number of seconds or an HTTP-date, and both
    appear in the wild. Honouring it matters: a rate limiter that says "wait
    20 seconds" and gets another request in 2 will usually extend the
    penalty rather than serve it, so guessing our own backoff is worse than
    obeying theirs.
    """
    if response is None:
        return None

    raw = response.headers.get("Retry-After")
    if not raw:
        return None

    try:
        return max(0.0, float(raw))
    except (TypeError, ValueError):
        pass

    try:
        when = email.utils.parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    if when is None:
        return None

    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (when - now).total_seconds())


def _backoff_seconds(attempt: int, retry_after: float | None) -> float:
    """
    How long to wait before attempt *attempt* (0-based).

    Exponential from the configured base, capped, with full jitter. The
    jitter is not decoration: without it every caller that got rate-limited
    in the same second retries in the same second, which reproduces the
    burst that caused the limit. Randomising across the interval spreads
    them out.

    A server-supplied Retry-After wins over the computed value, but is still
    capped -- a provider asking us to wait ten minutes is a failure to
    report, not a delay to sit through, because someone is waiting.
    """
    if retry_after is not None:
        return min(retry_after, settings.llm_backoff_max_seconds)

    window = min(
        settings.llm_backoff_base_seconds * (2**attempt),
        settings.llm_backoff_max_seconds,
    )
    return random.uniform(0, window)


class OpenAICompatibleProvider(BaseLLMProvider):
    """
    Speaks the OpenAI chat-completions HTTP schema (POST {base_url}/chat/completions).

    This is the primary, real implementation: OpenAI's own hosted API uses
    this exact schema, and so do Ollama, LM Studio, vLLM, LiteLLM, and
    LocalAI when run in OpenAI-compatible mode -- point `base_url` at any of
    them and this works unchanged. `OpenAIProvider` is a thin subclass that
    just pins the default base_url to OpenAI's hosted endpoint.

    Transient failures are retried. This used to be a single POST, which
    meant one rate limit or one bad gateway became a 502 in the user's face
    for a request that would have succeeded a second later -- and rate
    limits are not an edge case on a shared or free-tier key.

    Two bounds keep that from becoming its own problem. Attempts are capped,
    and so is *total elapsed time*: a person is waiting on this call, and a
    generation that takes a minute to succeed has already failed as far as
    they are concerned. Retrying stops at the deadline even with attempts
    left over.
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

        started = time.monotonic()
        last_error: Exception | None = None

        for attempt in range(settings.llm_max_attempts):
            if attempt:
                retry_after = _retry_after_seconds(getattr(last_error, "response", None))
                delay = _backoff_seconds(attempt - 1, retry_after)
                # Checked against the deadline *before* sleeping, so we never
                # wait out a delay only to abandon the attempt it was for.
                if time.monotonic() - started + delay > settings.llm_retry_deadline_seconds:
                    break
                time.sleep(delay)

            try:
                response = httpx.post(
                    f"{base_url}/chat/completions",
                    json=payload,
                    headers=headers,
                    timeout=settings.llm_timeout_seconds,
                )
                response.raise_for_status()
                return self._parse(response)

            except httpx.HTTPStatusError as exc:
                last_error = exc
                if exc.response.status_code not in _RETRYABLE_STATUS:
                    break
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                # The request never got an answer -- a dropped connection, a
                # DNS blip, a read timeout. Worth one more go.
                last_error = exc
            except httpx.HTTPError as exc:
                last_error = exc
                break

        attempts = f" after {settings.llm_max_attempts} attempts" if settings.llm_max_attempts > 1 else ""
        raise LLMProviderCallError(
            f"Call to LLM provider failed{attempts}: {last_error}"
        ) from last_error

    def _parse(self, response) -> ProviderResponse:
        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            # Not retried: a provider that answers 200 with a shape we don't
            # understand will answer the same way again.
            raise LLMProviderCallError(
                f"LLM provider returned an unexpected response shape: {exc}"
            ) from exc
        # Falls back to the configured model when the response omits it --
        # some OpenAI-compatible servers do.
        return ProviderResponse(raw_content=content, model=body.get("model", self.config.model))
