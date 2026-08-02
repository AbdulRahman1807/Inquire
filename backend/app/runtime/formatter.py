"""
app/runtime/formatter.py

Result formatter — the last stage of the runtime pipeline.

The formatter is intentionally dumb:
- It knows nothing about SQL, statement types, or permissions.
- It receives only ``RawExecutionResult`` / ``ExplainResult`` / error info.
- It produces a standardised ``ExecutionResponse`` dict / object.

Keeping the formatter ignorant means its interface never needs to change when
new statement types are added or validation rules evolve.
"""

from app.runtime.exceptions import ExecutionError
from app.runtime.models import ExplainResult, RawExecutionResult


class ResultFormatter:
    """
    Converts raw executor output into the standardised API response shape.

    Usage::

        formatter = ResultFormatter()

        # Success path
        response = formatter.format_success(raw_result)

        # Error path
        response = formatter.format_error(exc)

        # EXPLAIN path
        response = formatter.format_explain(explain_result)

    The formatter is stateless and thread-safe.
    """

    def format_success(self, result: RawExecutionResult) -> dict:
        """
        Format a successful execution result.

        Returns a dict matching the ``ExecutionResponse`` Pydantic schema.
        The dict is used directly in the service layer so that the formatter
        has no FastAPI dependency.
        """
        return {
            "success": True,
            "execution_time_ms": result.execution_time_ms,
            "rows_affected": result.rows_affected,
            "columns": result.columns,
            "rows": result.rows,
            "truncated": result.truncated,
            "error": None,
            "explain_plan": None,
        }

    def format_error(self, error: ExecutionError) -> dict:
        """
        Format a failed execution.

        The error message from the typed ExecutionError subclass is already
        sanitized (raw psycopg tracebacks are stripped at the executor level).
        """
        return {
            "success": False,
            "execution_time_ms": None,
            "rows_affected": 0,
            "columns": [],
            "rows": [],
            "truncated": False,
            "error": str(error),
            "explain_plan": None,
        }

    def format_explain(self, result: ExplainResult) -> dict:
        """
        Format an EXPLAIN [ANALYZE] result.

        The execution plan is returned as-is in ``explain_plan`` and the
        ``rows`` field is empty (EXPLAIN doesn't return data rows).
        """
        return {
            "success": True,
            "execution_time_ms": result.execution_time_ms,
            "rows_affected": 0,
            "columns": [],
            "rows": [],
            "truncated": False,
            "error": None,
            "explain_plan": result.plan_rows,
        }
