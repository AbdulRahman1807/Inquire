"""Output-format contract and few-shot examples shared by every prompt."""

import json

OUTPUT_FORMAT_INSTRUCTIONS = """Respond with a single JSON object and nothing else, in exactly this shape:
{"sql": "<the SQL query, or an empty string if one cannot be generated>", "explanation": "<a one or two sentence plain-English explanation>"}
Do not include markdown code fences, commentary, or any text outside that JSON object."""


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
