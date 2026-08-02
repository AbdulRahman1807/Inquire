"""
app/runtime/__init__.py

SQL Runtime subsystem package.

Exports the primary entry-points so callers can do:

    from app.runtime import SQLValidator, SQLExecutor, ResultFormatter

Internal modules (classifier, permissions, exceptions, models) are also
accessible directly but are primarily consumed by execution_service.
"""

from app.runtime.classifier import StatementType, classify
from app.runtime.executor import SQLExecutor
from app.runtime.formatter import ResultFormatter
from app.runtime.permissions import RuntimePermissionChecker
from app.runtime.validator import SQLValidator

__all__ = [
    "classify",
    "ResultFormatter",
    "RuntimePermissionChecker",
    "SQLExecutor",
    "SQLValidator",
    "StatementType",
]
