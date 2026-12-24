"""
Parses an LLM's raw text response into structured SQL + explanation.

This is the "Validation" step from the SQL Generator pipeline: it validates
that the LLM actually followed the output-format contract from
app.ai.prompts.templates, not that the resulting SQL is safe or executable
-- dialect/permission-level SQL validation belongs to the execution/runtime
module this branch explicitly does not own.
"""

import json
import re
from dataclasses import dataclass

_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$")

# A reply that was meant to be JSON or SQL, so not something to show a person.
_NOT_PROSE_RE = re.compile(r"[{}]|```|^(?:SELECT|WITH|INSERT|UPDATE|DELETE)\b")


class ResponseParseError(Exception):
    """Raised when the LLM's raw output doesn't match the expected JSON contract."""


@dataclass
class ParsedSQLResponse:
    sql: str
    #: Written for the person who asked, in their terms. This is what the
    #: conversation shows them.
    answer: str
    #: Written for whoever checks the query before it runs. May be technical.
    sql_explanation: str


def _string_field(data: dict, *names: str) -> str | None:
    """First present string among *names*, or None."""
    for name in names:
        value = data.get(name)
        if isinstance(value, str):
            return value.strip()
    return None


def parse_llm_response(raw_content: str | None) -> ParsedSQLResponse:
    text = _CODE_FENCE_RE.sub("", (raw_content or "").strip()).strip()
    if not text:
        raise ResponseParseError("LLM response was empty")

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        # Models drop the format when a message isn't about data, and answer
        # in plain words. Those words are the reply. They never become `sql`,
        # so nothing in them can run.
        if not _NOT_PROSE_RE.search(text):
            return ParsedSQLResponse(sql="", answer=text, sql_explanation="")
        raise ResponseParseError(
            f"LLM response was not valid JSON: {exc}. It began: {text[:200]!r}"
        ) from exc

    if not isinstance(data, dict):
        raise ResponseParseError("LLM response JSON is not an object")

    sql = data.get("sql")
    if not isinstance(sql, str):
        raise ResponseParseError("LLM response is missing a string 'sql' field")

    # `explanation` is the older single-field contract, where one sentence
    # served both readers. Accepting it as a fallback keeps a weaker model
    # that ignores half the instructions usable, rather than turning a
    # partially-followed format into a hard 502 -- but it is a fallback, not
    # a supported shape: what it produces is SQL narration in the chat
    # bubble, which is exactly what the split exists to stop.
    answer = _string_field(data, "answer", "explanation")
    sql_explanation = _string_field(data, "sql_explanation", "explanation")

    if answer is None:
        raise ResponseParseError(
            "LLM response is missing a string 'answer' field (or a legacy 'explanation')"
        )

    return ParsedSQLResponse(
        sql=sql.strip(),
        answer=answer,
        sql_explanation=sql_explanation or "",
    )
