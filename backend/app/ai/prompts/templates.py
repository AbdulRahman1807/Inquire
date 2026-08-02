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


FEW_SHOT_EXAMPLES = [
    {
        "question": "Show me the 5 most recent orders",
        "sql": "SELECT * FROM orders ORDER BY created_at DESC LIMIT 5;",
        "explanation": "Selects all columns from orders, sorted by most recent first, limited to 5 rows.",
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


def render_few_shot_examples() -> str:
    lines = ["Examples:"]
    for example in FEW_SHOT_EXAMPLES:
        answer = json.dumps({"sql": example["sql"], "explanation": example["explanation"]})
        lines.append(f'Q: {example["question"]}')
        lines.append(f"A: {answer}")
    return "\n".join(lines)
