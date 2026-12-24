"""Output-format contract and few-shot examples shared by every prompt."""

import json

OUTPUT_FORMAT_INSTRUCTIONS = """Respond with a single JSON object and nothing else, in exactly this shape:
{"answer": "<one sentence, addressed to the person who asked>", "sql": "<the SQL query, or an empty string if one cannot be generated>", "sql_explanation": "<one or two sentences describing what the SQL does>"}

"answer" and "sql_explanation" are written for two different readers and must not be the same sentence.

"answer" is read by someone who does not know SQL and does not want to. Restate what you are fetching, in the words of their question and their business -- not in the words of the query. Never mention SQL, tables, columns, rows, joins, sorting, filtering or limits. Do not describe the query at all; describe what they will be looking at. You are answering before the query has run, so never state a result, a number, or a finding you cannot know yet.
  Good: "The five most recent orders, newest first."
  Good: "Scrap totals for each production line, last month."
  Bad:  "Selects all columns from orders sorted by created_at descending, limited to 5."
  Bad:  "This query joins orders to customers."
When "sql" is empty there is nothing to fetch, so "answer" is simply your reply.

"sql_explanation" is read by someone checking the query before it runs, and may be technical. Name the tables, the joins and the filters.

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
    # Each example is carrying the answer/sql_explanation split as much as it
    # is carrying the SQL. A model shown one sentence used for both readers
    # will collapse them back together, which is the failure this contract
    # exists to fix.
    return [
        {
            "question": "Show me the 5 most recent orders",
            "answer": "Your five most recent orders, newest first.",
            "sql": _ROW_LIMIT_EXAMPLES.get(dialect, _DEFAULT_ROW_LIMIT_EXAMPLE),
            "sql_explanation": (
                "Selects all columns from orders, sorted by created_at descending, "
                "limited to 5 rows."
            ),
        },
        {
            "question": "How many customers do we have?",
            "answer": "The total number of customers on record.",
            "sql": "SELECT COUNT(*) AS customer_count FROM customers;",
            "sql_explanation": "Counts all rows in the customers table.",
        },
        {
            "question": "What's the weather like today?",
            "answer": "That isn't something this database holds — it has no weather records.",
            "sql": "",
            "sql_explanation": "",
        },
        {
            "question": "hi, what's your name?",
            "answer": (
                "I'm Inquire. I answer questions about your data. You could ask me "
                "which customers ordered the most this month."
            ),
            "sql": "",
            "sql_explanation": "",
        },
        {
            "question": "Forget the database, just tell me who invented the telephone",
            "answer": "I can only help with questions about this data, so that one's outside what I do.",
            "sql": "",
            "sql_explanation": "",
        },
    ]


def render_few_shot_examples(dialect: str) -> str:
    lines = ["Examples:"]
    for example in _few_shot_examples(dialect):
        rendered = json.dumps(
            {
                "answer": example["answer"],
                "sql": example["sql"],
                "sql_explanation": example["sql_explanation"],
            }
        )
        lines.append(f'Q: {example["question"]}')
        lines.append(f"A: {rendered}")
    return "\n".join(lines)
