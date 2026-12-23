"""
app/ai/judge.py

The place for the model that judges whether generated SQL really answers the
question. Not built yet: every statement gets RUN.

OrchestrationService calls this once per generated statement, after validation,
permission and table checks, and before anything touches the customer's
database. It is never a permission check; those have already passed.
"""

from enum import Enum


class Verdict(str, Enum):
    RUN = "run"
    CLARIFY = "clarify"
    REFUSE = "refuse"


class SQLJudge:
    def judge(self, *, question: str, sql: str) -> Verdict:
        return Verdict.RUN
