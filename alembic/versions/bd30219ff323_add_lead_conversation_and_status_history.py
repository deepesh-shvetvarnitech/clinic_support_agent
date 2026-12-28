"""add lead conversation and status history

Revision ID: bd30219ff323
Revises: 20b6c0d1e52e
Create Date: 2026-12-23 19:03:00.807103
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "bd30219ff323"
down_revision: Union[str, Sequence[str], None] = "20b6c0d1e52e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "lead_status_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("lead_id", sa.Integer(), nullable=False),
        sa.Column("admin_user_id", sa.Integer(), nullable=False),
        sa.Column("previous_status", sa.String(length=20), nullable=True),
        sa.Column("new_status", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["admin_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["lead_id"],
            ["leads.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index(
        "ix_lead_status_history_admin_user_id",
        "lead_status_history",
        ["admin_user_id"],
        unique=False,
    )
    op.create_index(
        "ix_lead_status_history_created_at",
        "lead_status_history",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        "ix_lead_status_history_lead_id",
        "lead_status_history",
        ["lead_id"],
        unique=False,
    )

    op.add_column(
        "leads",
        sa.Column("conversation_id", sa.Integer(), nullable=True),
    )
    op.create_index(
        "ix_leads_conversation_id",
        "leads",
        ["conversation_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_leads_conversation_id_conversations",
        "leads",
        "conversations",
        ["conversation_id"],
        ["id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        "fk_leads_conversation_id_conversations",
        "leads",
        type_="foreignkey",
    )
    op.drop_index("ix_leads_conversation_id", table_name="leads")
    op.drop_column("leads", "conversation_id")

    op.drop_index(
        "ix_lead_status_history_lead_id",
        table_name="lead_status_history",
    )
    op.drop_index(
        "ix_lead_status_history_created_at",
        table_name="lead_status_history",
    )
    op.drop_index(
        "ix_lead_status_history_admin_user_id",
        table_name="lead_status_history",
    )
    op.drop_table("lead_status_history")
