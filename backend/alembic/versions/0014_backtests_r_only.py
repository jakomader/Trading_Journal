"""Бэктесты только в R: без стартового счёта, валюты и риска

Revision ID: 0014
Revises: 0013
Create Date: 2026-10-31 18:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('backtests') as b:
        for c in ('start_balance', 'currency', 'risk_pct', 'compounding'):
            b.drop_column(c)


def downgrade() -> None:
    with op.batch_alter_table('backtests') as b:
        b.add_column(sa.Column('start_balance', sa.Float(), nullable=False, server_default='100000'))
        b.add_column(sa.Column('currency', sa.String(length=4), nullable=False, server_default='USD'))
        b.add_column(sa.Column('risk_pct', sa.Float(), nullable=False, server_default='0.01'))
        b.add_column(sa.Column('compounding', sa.Boolean(), nullable=False, server_default='0'))
