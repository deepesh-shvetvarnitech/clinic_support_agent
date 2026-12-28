from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.admin_note import AdminNote
    from app.models.conversation import Conversation
    from app.models.customer_profile import CustomerProfile
    from app.models.knowledge_document import KnowledgeDocument
    from app.models.lead import Lead
    from app.models.lead_admin_note import LeadAdminNote
    from app.models.lead_status_history import LeadStatusHistory


class User(Base):
    __tablename__ = "users"

    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        CheckConstraint(
            "role IN ('customer', 'admin')",
            name="ck_users_role",
        ),
        Index("ix_users_role", "role"),
        Index("ix_users_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    password_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    full_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="customer",
        server_default="customer",
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    is_verified: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    profile: Mapped[CustomerProfile | None] = relationship(
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    conversations: Mapped[list[Conversation]] = relationship(
        back_populates="user",
        passive_deletes="all",
    )

    leads: Mapped[list[Lead]] = relationship(
        back_populates="user",
        passive_deletes="all",
    )

    uploaded_documents: Mapped[list[KnowledgeDocument]] = relationship(
        back_populates="uploaded_by",
        foreign_keys="KnowledgeDocument.uploaded_by_user_id",
        passive_deletes="all",
    )

    approved_documents: Mapped[list[KnowledgeDocument]] = relationship(
        back_populates="approved_by",
        foreign_keys="KnowledgeDocument.approved_by_user_id",
        passive_deletes="all",
    )

    admin_notes: Mapped[list[AdminNote]] = relationship(
        back_populates="admin_user",
        passive_deletes="all",
    )

    lead_status_updates: Mapped[list[LeadStatusHistory]] = relationship(
        back_populates="updated_by",
        passive_deletes="all",
    )

    lead_admin_notes: Mapped[list[LeadAdminNote]] = relationship(
        back_populates="admin_user",
        passive_deletes="all",
    )
