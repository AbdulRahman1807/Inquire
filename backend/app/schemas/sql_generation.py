"""
Shared contract between the SQL Runtime and AI Query Engine teams.

This is the single source of truth for SQLGenerationResult.
Both the AI team (producer) and the Runtime team (consumer) import from here.
Nobody duplicates this class.
"""

from pydantic import BaseModel, Field


class SQLGenerationResult(BaseModel):
    """
    The output of the AI Query Engine — a generated SQL statement plus context.

    Runtime receives this as its primary input.
    Runtime never generates SQL; it only consumes this contract.
    """

    sql: str = Field(..., description="The generated SQL statement to execute.")
    explanation: str | None = Field(
        default=None,
        description=(
            "What the SQL does, for whoever reviews it before it runs. May name "
            "tables and joins. This is NOT the line shown to the person who asked "
            "the question -- see ChatResponse.answer, which is written for someone "
            "who does not read SQL."
        ),
    )
    confidence: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="AI confidence score in the generated SQL (0.0–1.0).",
    )
    metadata: dict = Field(
        default_factory=dict,
        description="Arbitrary key-value context from the AI layer (model used, tokens, etc.).",
    )
