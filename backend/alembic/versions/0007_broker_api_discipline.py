"""T-Invest API, чек-лист сетапа, теги ошибок, тейк-профит, MAE/MFE

Revision ID: 0007
Revises: 0006
Create Date: 2026-10-04 15:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('accounts', schema=None) as b:
        b.add_column(sa.Column('tinvest_account_id', sa.String(length=64), nullable=True))
        b.add_column(sa.Column('api_enabled', sa.Boolean(), server_default='0', nullable=False))
        b.add_column(sa.Column('sync_from', sa.Date(), nullable=True))
        b.add_column(sa.Column('last_sync_at', sa.DateTime(), nullable=True))
        b.add_column(sa.Column('last_sync_info', sa.JSON(), nullable=True))
    with op.batch_alter_table('cash_flows', schema=None) as b:
        b.add_column(sa.Column('external_id', sa.String(length=64), nullable=True))
        b.create_index(b.f('ix_cash_flows_external_id'), ['external_id'], unique=False)
    with op.batch_alter_table('instruments', schema=None) as b:
        b.add_column(sa.Column('tinvest_uid', sa.String(length=64), nullable=True))
        b.add_column(sa.Column('figi', sa.String(length=32), nullable=True))
        b.add_column(sa.Column('class_code', sa.String(length=32), nullable=True))
        b.add_column(sa.Column('lot', sa.Integer(), nullable=True))
        b.add_column(sa.Column('point_value', sa.Float(), nullable=True))
    with op.batch_alter_table('setups', schema=None) as b:
        b.add_column(sa.Column('rules', sa.JSON(), nullable=True))
    with op.batch_alter_table('tags', schema=None) as b:
        b.add_column(sa.Column('kind', sa.String(length=16), nullable=True))
    with op.batch_alter_table('trades', schema=None) as b:
        b.add_column(sa.Column('take_profit', sa.Float(), nullable=True))
        b.add_column(sa.Column('checklist', sa.JSON(), nullable=True))
        b.add_column(sa.Column('mae', sa.Float(), nullable=True))
        b.add_column(sa.Column('mfe', sa.Float(), nullable=True))
        b.add_column(sa.Column('excursion_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('trades', schema=None) as b:
        for c in ('excursion_at', 'mfe', 'mae', 'checklist', 'take_profit'):
            b.drop_column(c)
    with op.batch_alter_table('tags', schema=None) as b:
        b.drop_column('kind')
    with op.batch_alter_table('setups', schema=None) as b:
        b.drop_column('rules')
    with op.batch_alter_table('instruments', schema=None) as b:
        for c in ('point_value', 'lot', 'class_code', 'figi', 'tinvest_uid'):
            b.drop_column(c)
    with op.batch_alter_table('cash_flows', schema=None) as b:
        b.drop_index(b.f('ix_cash_flows_external_id'))
        b.drop_column('external_id')
    with op.batch_alter_table('accounts', schema=None) as b:
        for c in ('last_sync_info', 'last_sync_at', 'sync_from', 'api_enabled', 'tinvest_account_id'):
            b.drop_column(c)
