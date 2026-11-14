"""Привычки, распорядок дня и задачи

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-14 12:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('habits',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=128), nullable=False),
        sa.Column('emoji', sa.String(length=16), nullable=True),
        sa.Column('color', sa.String(length=16), nullable=True),
        sa.Column('time', sa.String(length=5), nullable=True),
        sa.Column('weekdays', sa.JSON(), nullable=False),
        sa.Column('target', sa.Integer(), nullable=False),
        sa.Column('start_date', sa.Date(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('archived', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table('habit_logs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('habit_id', sa.Integer(), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('value', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['habit_id'], ['habits.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('habit_id', 'day', name='uq_habit_log_day'),
    )
    op.create_index('ix_habit_logs_habit_id', 'habit_logs', ['habit_id'])
    op.create_table('tasks',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=300), nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('due', sa.Date(), nullable=True),
        sa.Column('priority', sa.Integer(), nullable=False),
        sa.Column('list_name', sa.String(length=64), nullable=True),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('done_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )


def downgrade() -> None:
    op.drop_table('tasks')
    op.drop_index('ix_habit_logs_habit_id', 'habit_logs')
    op.drop_table('habit_logs')
    op.drop_table('habits')
