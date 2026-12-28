from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.lead import Lead
    from app.models.user import User


class LeadStatusHistory(Base):
    __tablename__ = "lead_status_history"

    __table_args__ = (
        Index("ix_lead_status_history_lead_id", "lead_id"),
        Index("ix_lead_status_history_admin_user_id", "admin_user_id"),
        Index("ix_lead_status_history_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    lead_id: Mapped[int] = mapped_column(
        ForeignKey("leads.id", ondelete="CASCADE"),
        nullable=False,
    )

    admin_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    previous_status: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )

    new_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    lead: Mapped[Lead] = relationship(
        back_populates="status_history",
    )

    updated_by: Mapped[User] = relationship(
        back_populates="lead_status_updates",
    )

