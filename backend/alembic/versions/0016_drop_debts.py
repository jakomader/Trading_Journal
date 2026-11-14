"""Долги и кредиты убраны: операции по долгам и сами долги удаляются

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-14 20:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DELETE FROM fin_operations WHERE kind = 'debt' OR debt_id IS NOT NULL")
    with op.batch_alter_table('fin_operations') as b:
        b.drop_column('debt_id')
    op.drop_table('fin_debts')


def downgrade() -> None:
    op.create_table('fin_debts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=128), nullable=False),
        sa.Column('direction', sa.String(length=8), nullable=False),
        sa.Column('currency', sa.String(length=4), nullable=False),
        sa.Column('initial_balance', sa.Float(), nullable=False),
        sa.Column('opened_at', sa.Date(), nullable=False),
        sa.Column('due_date', sa.Date(), nullable=True),
        sa.Column('interest_rate', sa.Float(), nullable=True),
        sa.Column('monthly_payment', sa.Float(), nullable=True),
        sa.Column('closed', sa.Boolean(), nullable=False),
        sa.Column('comment', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('fin_operations') as b:
        b.add_column(sa.Column('debt_id', sa.Integer(), sa.ForeignKey('fin_debts.id', ondelete='CASCADE'), nullable=True))
