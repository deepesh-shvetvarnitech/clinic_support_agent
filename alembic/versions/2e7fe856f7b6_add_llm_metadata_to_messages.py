
"""add llm metadata to messages

Revision ID: 2e7fe856f7b6
Revises: d3b91880f400
Create Date: 2026-12-09 16:37:09.366073

"""

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "2e7fe856f7b6"
down_revision: str = "d3b91880f400"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add LLM metadata columns to messages."""
    op.add_column(
        "messages",
        sa.Column("llm_provider", sa.String(length=50), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column("llm_model", sa.String(length=100), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column("total_tokens", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    """Remove LLM metadata columns from messages."""
    op.drop_column("messages", "total_tokens")
    op.drop_column("messages", "completion_tokens")
    op.drop_column("messages", "prompt_tokens")
    op.drop_column("messages", "llm_model")
    op.drop_column("messages", "llm_provider")
