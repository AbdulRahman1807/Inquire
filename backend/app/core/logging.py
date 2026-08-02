"""
Wires up `settings.log_level` (defined since Phase 1 but previously unused)
to Python's root logger, so app-level `logging.getLogger(__name__).info(...)`
calls are actually visible instead of silently swallowed under the default
WARNING root level.
"""

import logging

from app.core.config import settings


def configure_logging() -> None:
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
    )
