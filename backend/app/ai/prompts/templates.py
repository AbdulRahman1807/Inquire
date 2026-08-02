"""Output-format contract and few-shot examples shared by every prompt."""

import json

OUTPUT_FORMAT_INSTRUCTIONS = """Respond with a single JSON object and nothing else, in exactly this shape:
{"sql": "<the SQL query, or an empty string if one cannot be generated>", "explanation": "<a one or two sentence plain-English explanation>"}
Do not include markdown code fences, commentary, or any text outside that JSON object."""


REPAIR_INSTRUCTIONS = """The statement above was your previous answer to this question, and the database rejected it with that error.

Correct it:
- Fix only what the error is complaining about. Keep the same intent as the original question -- you are repairing a query, not reinterpreting the request.
- Read the error carefully. If it names a column or table that does not exist, find the right one in the schema above rather than inventing a variant of the same name.
- Your answer must be a SELECT. Nothing else will be accepted here, so if the only way to satisfy the question is to modify data, return an empty string for "sql" and say so in "explanation".
- If the error cannot be fixed from the schema you were given -- the data genuinely isn't there -- return an empty string for "sql" and explain why. A second wrong guess is worse than admitting the first one failed."""


# Row limiting is the one place the few-shots have to change per database,
# and getting it wrong is worse than omitting the example: showing a T-SQL
# prompt `LIMIT 5` actively teaches the model syntax SQL Server will reject.
#
# Deliberately not derived from ExecutionDialect.paginate(). That method
# builds a *safety wrapper* around a statement the model already wrote --
# subquery, row budget, no assumptions about the inner SQL. These are
# idiomatic SQL a person would write by hand, which is what a few-shot has
# to demonstrate. Same subject, different jobs; collapsing them would make
# both worse.
_ROW_LIMIT_EXAMPLES: dict[str, str] = {
    "postgresql": "SELECT * FROM orders ORDER BY created_at DESC LIMIT 5;",
    "mysql": "SELECT * FROM orders ORDER BY created_at DESC LIMIT 5;",
    "mssql": "SELECT TOP (5) * FROM orders ORDER BY created_at DESC;",
    "oracle": "SELECT * FROM orders ORDER BY created_at DESC FETCH FIRST 5 ROWS ONLY;",
}

#: Used when a dialect has no entry above. ANSI SQL:2008, understood by
#: PostgreSQL, SQL Server and Oracle -- correct more often than LIMIT is,
#: and never silently wrong in a way that teaches a bad habit.
_DEFAULT_ROW_LIMIT_EXAMPLE = (
    "SELECT * FROM orders ORDER BY created_at DESC FETCH FIRST 5 ROWS ONLY;"
)


def _few_shot_examples(dialect: str) -> list[dict[str, str]]:
    return [
        {
            "question": "Show me the 5 most recent orders",
            "sql": _ROW_LIMIT_EXAMPLES.get(dialect, _DEFAULT_ROW_LIMIT_EXAMPLE),
            "explanation": (
                "Selects all columns from orders, sorted by most recent first, "
                "limited to 5 rows."
            ),
        },
        {
            "question": "How many customers do we have?",
            "sql": "SELECT COUNT(*) AS customer_count FROM customers;",
            "explanation": "Counts all rows in the customers table.",
        },
        {
            "question": "What's the weather like today?",
            "sql": "",
            "explanation": "This question isn't answerable from the connected database's schema.",
        },
    ]


def render_few_shot_examples(dialect: str) -> str:
    lines = ["Examples:"]
    for example in _few_shot_examples(dialect):
        answer = json.dumps({"sql": example["sql"], "explanation": example["explanation"]})
        lines.append(f'Q: {example["question"]}')
        lines.append(f"A: {answer}")
    return "\n".join(lines)
