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


class ResponseParseError(Exception):
    """Raised when the LLM's raw output doesn't match the expected JSON contract."""


@dataclass
class ParsedSQLResponse:
    sql: str
    explanation: str


def parse_llm_response(raw_content: str) -> ParsedSQLResponse:
    text = _CODE_FENCE_RE.sub("", raw_content.strip()).strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ResponseParseError(f"LLM response was not valid JSON: {exc}") from exc

    if not isinstance(data, dict) or "sql" not in data or "explanation" not in data:
        raise ResponseParseError("LLM response JSON is missing the required 'sql'/'explanation' keys")

    sql = data["sql"]
    explanation = data["explanation"]

    if not isinstance(sql, str) or not isinstance(explanation, str):
        raise ResponseParseError("LLM response 'sql' and 'explanation' must both be strings")

    return ParsedSQLResponse(sql=sql.strip(), explanation=explanation.strip())
