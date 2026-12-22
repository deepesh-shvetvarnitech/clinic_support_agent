from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class KnowledgeSourceTrace(Base):
    __tablename__ = "knowledge_source_traces"

    __table_args__ = (
        Index(
            "ix_knowledge_source_traces_message_id",
            "message_id",
        ),
        Index(
            "ix_knowledge_source_traces_document_id",
            "document_id",
        ),
        Index(
            "ix_knowledge_source_traces_chunk_id",
            "chunk_id",
        ),
    )

    id: Mapped[int] = mapped_column(
        primary_key=True,
    )

    message_id: Mapped[int] = mapped_column(
        ForeignKey(
            "messages.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    document_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "knowledge_documents.id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )

    chunk_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "knowledge_chunks.id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )

    document_title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    source_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    chunk_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    source_page: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    similarity: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )

    semantic_rank: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    keyword_rank: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    rrf_score: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.0,
        server_default="0",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
