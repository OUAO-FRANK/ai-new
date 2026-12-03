from sqlalchemy import ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base, DB_TIMESTAMP


SUPPORT_DOCUMENT_PREFIX = "support-faq-"


class SupportKnowledgeDraft(Base):
    __tablename__ = "support_knowledge_drafts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ticket_id: Mapped[str] = mapped_column(String(64), ForeignKey("tickets.id"), unique=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(255), nullable=False)
    edition_ids: Mapped[list[str] | None] = mapped_column(JSON(none_as_null=True))
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[float] = mapped_column(DB_TIMESTAMP, nullable=False)
    updated_by: Mapped[str] = mapped_column(String(255), nullable=False)
    published_knowledge_id: Mapped[str | None] = mapped_column(String(64), index=True)
    published_at: Mapped[float | None] = mapped_column(DB_TIMESTAMP)
    published_by: Mapped[str | None] = mapped_column(String(255))
    withdrawn_at: Mapped[float | None] = mapped_column(DB_TIMESTAMP)
    withdrawn_by: Mapped[str | None] = mapped_column(String(255))

    def to_dict(self) -> dict:
        return {
            "id": self.id, "ticket_id": self.ticket_id, "status": self.status,
            "title": self.title, "content": self.content, "source": self.source,
            "edition_ids": self.edition_ids or [], "revision": self.revision, "knowledge_id": self.published_knowledge_id,
            "updated_at": self.updated_at, "updated_by": self.updated_by,
            "published_at": self.published_at, "published_by": self.published_by,
            "withdrawn_at": self.withdrawn_at, "withdrawn_by": self.withdrawn_by,
        }
