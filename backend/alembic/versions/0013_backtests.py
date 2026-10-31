"""Бэктесты и их сделки

Revision ID: 0013
Revises: 0012
Create Date: 2026-10-31 12:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('backtests',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=128), nullable=False),
        sa.Column('setup_id', sa.Integer(), nullable=True),
        sa.Column('instrument', sa.String(length=64), nullable=True),
        sa.Column('timeframe', sa.String(length=16), nullable=True),
        sa.Column('period_from', sa.Date(), nullable=True),
        sa.Column('period_to', sa.Date(), nullable=True),
        sa.Column('start_balance', sa.Float(), nullable=False),
        sa.Column('currency', sa.String(length=4), nullable=False),
        sa.Column('risk_pct', sa.Float(), nullable=False),
        sa.Column('compounding', sa.Boolean(), nullable=False),
        sa.Column('fee_r', sa.Float(), nullable=False),
        sa.Column('rules', sa.Text(), nullable=True),
        sa.Column('conclusions', sa.Text(), nullable=True),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.ForeignKeyConstraint(['setup_id'], ['setups.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table('backtest_trades',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('backtest_id', sa.Integer(), nullable=False),
        sa.Column('at', sa.DateTime(), nullable=False),
        sa.Column('direction', sa.String(length=5), nullable=False),
        sa.Column('entry', sa.Float(), nullable=True),
        sa.Column('stop', sa.Float(), nullable=True),
        sa.Column('take', sa.Float(), nullable=True),
        sa.Column('exit', sa.Float(), nullable=True),
        sa.Column('r', sa.Float(), nullable=False),
        sa.Column('tags', sa.JSON(), nullable=True),
        sa.Column('comment', sa.Text(), nullable=True),
        sa.Column('image_path', sa.String(length=255), nullable=True),
        sa.Column('thumb_path', sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(['backtest_id'], ['backtests.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_backtest_trades_backtest_id', 'backtest_trades', ['backtest_id'])


def downgrade() -> None:
    op.drop_index('ix_backtest_trades_backtest_id', 'backtest_trades')
    op.drop_table('backtest_trades')
    op.drop_table('backtests')
