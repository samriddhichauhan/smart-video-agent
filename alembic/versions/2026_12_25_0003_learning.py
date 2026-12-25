"""Learning: study guides, flashcards with revision history, quiz levels, summary length.

Revision ID: 0003
Revises: 0002
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from db.base import UTCDateTime

revision: str = '0003'
down_revision: Union[str, Sequence[str], None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_TYPES = "type IN ('video', 'transcription', 'translation', 'summary', 'quiz')"
NEW_TYPES = "type IN ('video', 'transcription', 'translation', 'summary', 'quiz', 'study_guide')"
TYPE_CHECK = 'ck_processing_jobs_job_type'
JOB_FK = 'fk_processing_jobs_study_guide_id_study_guides'


def upgrade() -> None:
    op.create_table('study_guides',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('video_id', sa.Uuid(), nullable=False),
    sa.Column('transcript_id', sa.Uuid(), nullable=False),
    sa.Column('chapters', sa.JSON(), nullable=False),
    sa.Column('takeaways', sa.JSON(), nullable=False),
    sa.Column('notes', sa.JSON(), nullable=False),
    sa.Column('definitions', sa.JSON(), nullable=False),
    sa.Column('formulas', sa.JSON(), nullable=False),
    sa.Column('model_name', sa.String(length=64), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', UTCDateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.ForeignKeyConstraint(['transcript_id'], ['transcripts.id'], name=op.f('fk_study_guides_transcript_id_transcripts'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_study_guides_user_id_users'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['video_id'], ['videos.id'], name=op.f('fk_study_guides_video_id_videos'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_study_guides')),
    sa.UniqueConstraint('transcript_id', name='uq_study_guides_transcript_id')
    )
    op.create_index('ix_study_guides_user_id', 'study_guides', ['user_id'], unique=False)
    op.create_index('ix_study_guides_video_id', 'study_guides', ['video_id'], unique=False)

    op.create_table('flashcards',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('guide_id', sa.Uuid(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('front', sa.Text(), nullable=False),
    sa.Column('back', sa.Text(), nullable=False),
    sa.Column('box', sa.Integer(), nullable=False),
    sa.Column('review_count', sa.Integer(), nullable=False),
    sa.Column('due_at', UTCDateTime(), nullable=False),
    sa.Column('last_reviewed_at', UTCDateTime(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint('box >= 0 AND box <= 5', name=op.f('ck_flashcards_box_range')),
    sa.CheckConstraint('review_count >= 0', name=op.f('ck_flashcards_review_count_non_negative')),
    sa.ForeignKeyConstraint(['guide_id'], ['study_guides.id'], name=op.f('fk_flashcards_guide_id_study_guides'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_flashcards_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_flashcards')),
    sa.UniqueConstraint('guide_id', 'position', name='uq_flashcards_guide_id_position')
    )
    op.create_index('ix_flashcards_user_id_due_at', 'flashcards', ['user_id', 'due_at'], unique=False)

    op.create_table('flashcard_reviews',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('flashcard_id', sa.Uuid(), nullable=True),
    sa.Column('rating', sa.String(length=8), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', UTCDateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.CheckConstraint("rating IN ('again', 'good', 'easy')", name=op.f('ck_flashcard_reviews_rating')),
    sa.ForeignKeyConstraint(['flashcard_id'], ['flashcards.id'], name=op.f('fk_flashcard_reviews_flashcard_id_flashcards'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_flashcard_reviews_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_flashcard_reviews'))
    )
    op.create_index('ix_flashcard_reviews_flashcard_id', 'flashcard_reviews', ['flashcard_id'], unique=False)
    op.create_index('ix_flashcard_reviews_user_id_created_at', 'flashcard_reviews', ['user_id', 'created_at'], unique=False)

    # Plain SQL that PostgreSQL and SQLite both accept. Rebuilding these tables on SQLite
    # instead would clear the jobs that link to them.
    op.execute("ALTER TABLE summaries ADD COLUMN target_words INTEGER CONSTRAINT "
               "ck_summaries_target_words_positive CHECK (target_words IS NULL OR target_words > 0)")
    op.execute("ALTER TABLE quizzes ADD COLUMN difficulty VARCHAR(32) CONSTRAINT "
               "ck_quizzes_difficulty CHECK (difficulty IN ('easy', 'medium', 'hard'))")

    # Batch mode: SQLite copies the table (safe, nothing refers to it); PostgreSQL gets plain ALTERs.
    with op.batch_alter_table('processing_jobs') as batch:
        batch.drop_constraint(op.f(TYPE_CHECK), type_='check')
        batch.create_check_constraint(op.f(TYPE_CHECK), sa.text(NEW_TYPES))
        batch.add_column(sa.Column('study_guide_id', sa.Uuid(), nullable=True))
        batch.create_foreign_key(op.f(JOB_FK), 'study_guides', ['study_guide_id'], ['id'], ondelete='SET NULL')
    op.create_index('ix_processing_jobs_study_guide_id', 'processing_jobs', ['study_guide_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_processing_jobs_study_guide_id', table_name='processing_jobs')
    op.execute("DELETE FROM processing_jobs WHERE type = 'study_guide'")
    with op.batch_alter_table('processing_jobs') as batch:
        batch.drop_constraint(op.f(JOB_FK), type_='foreignkey')
        batch.drop_column('study_guide_id')
        batch.drop_constraint(op.f(TYPE_CHECK), type_='check')
        batch.create_check_constraint(op.f(TYPE_CHECK), sa.text(OLD_TYPES))
    op.drop_column('quizzes', 'difficulty')
    op.drop_column('summaries', 'target_words')
    op.drop_table('flashcard_reviews')
    op.drop_table('flashcards')
    op.drop_table('study_guides')
