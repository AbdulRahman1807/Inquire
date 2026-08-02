"""
app/runtime/confirmation.py

Determines which statement types may execute immediately and which require
an explicit confirmation step before running.

Only SELECT is considered safe to run without confirmation. INSERT, UPDATE,
and DELETE all mutate data -- even an INSERT changes customer data and
deserves the same explicit go-ahead as UPDATE/DELETE. DDL and UNKNOWN never
reach this check: the validator already rejects them outright.
"""

from app.runtime.classifier import StatementType


def requires_confirmation(statement_type: StatementType) -> bool:
    return statement_type != StatementType.SELECT
