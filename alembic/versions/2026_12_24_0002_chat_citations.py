"""Chat answers: citations and the result of the grounding check.

Revision ID: 0002
Revises: 0001
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('chat_messages', sa.Column('transcript_id', sa.Uuid(), nullable=True))
    op.add_column('chat_messages', sa.Column('citations', sa.JSON(), nullable=True))
    op.add_column('chat_messages', sa.Column('grounding', sa.String(length=16), nullable=True))


def downgrade() -> None:
    op.drop_column('chat_messages', 'grounding')
    op.drop_column('chat_messages', 'citations')
    op.drop_column('chat_messages', 'transcript_id')
