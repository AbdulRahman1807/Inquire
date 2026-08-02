"""
app/repositories/audit_log_repository.py

Data access layer for AuditLog records. No business logic -- only
SQL/ORM operations, matching every other repository in this codebase.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog


class AuditLogRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, log: AuditLog) -> AuditLog:
        self.db.add(log)
        self.db.commit()
        self.db.refresh(log)
        return log

    def list_all(self, *, limit: int = 50, offset: int = 0) -> tuple[list[AuditLog], int]:
        """Most-recent-first, paginated. Returns an (items, total_count) tuple."""
        base = select(AuditLog)
        total = self.db.scalar(select(func.count()).select_from(base.subquery())) or 0
        items = list(
            self.db.scalars(base.order_by(AuditLog.created_at.desc()).limit(limit).offset(offset))
        )
        return items, total
