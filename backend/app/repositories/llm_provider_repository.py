from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.llm_provider import LLMProvider


class LLMProviderRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, provider_id: UUID) -> LLMProvider | None:
        return self.db.get(LLMProvider, provider_id)

    def get_by_name(self, name: str) -> LLMProvider | None:
        stmt = select(LLMProvider).where(LLMProvider.name == name)
        return self.db.scalar(stmt)

    def get_active(self) -> LLMProvider | None:
        """
        The provider /ai/chat uses when none is specified explicitly.
        If multiple are (mis)configured as active, the most recently
        created one wins, deterministically.
        """
        stmt = (
            select(LLMProvider)
            .where(LLMProvider.is_active.is_(True))
            .order_by(LLMProvider.created_at.desc())
            .limit(1)
        )
        return self.db.scalar(stmt)

    def list_all(self) -> list[LLMProvider]:
        stmt = select(LLMProvider).order_by(LLMProvider.name)
        return list(self.db.scalars(stmt))

    def create(self, provider: LLMProvider) -> LLMProvider:
        self.db.add(provider)
        self.db.commit()
        self.db.refresh(provider)
        return provider

    def save(self, provider: LLMProvider) -> LLMProvider:
        self.db.commit()
        self.db.refresh(provider)
        return provider

    def delete(self, provider: LLMProvider) -> None:
        self.db.delete(provider)
        self.db.commit()
