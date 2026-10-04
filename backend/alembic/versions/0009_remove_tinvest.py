"""Удаление интеграции с T-Invest API: токен, привязка счетов, импортированные движения, поля и таблица

Revision ID: 0009
Revises: 0008
Create Date: 2026-10-04 16:30:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("PRAGMA secure_delete=ON")  # удалённое затирается в файле
    # данные: токен; движения, созданные импортом (не свои и не связанные с «Финансами»); импортированные сделки
    # становятся обычными ручными; инструменты из импорта — удаляются, если нигде не используются
    op.execute("DELETE FROM settings WHERE key LIKE 'secret.%'")
    op.execute("DELETE FROM cash_flows WHERE external_id IS NOT NULL AND comment = 'T-Invest' "
               "AND id NOT IN (SELECT cash_flow_id FROM fin_operations WHERE cash_flow_id IS NOT NULL)")
    op.execute("UPDATE trades SET source = 'manual', import_hash = NULL WHERE source = 'tinvest'")
    op.execute("DELETE FROM instruments WHERE source = 'tinvest' "
               "AND id NOT IN (SELECT instrument_id FROM trades WHERE instrument_id IS NOT NULL) "
               "AND id NOT IN (SELECT instrument_id FROM notes WHERE instrument_id IS NOT NULL) "
               "AND id NOT IN (SELECT instrument_id FROM fin_holdings WHERE instrument_id IS NOT NULL)")
    op.execute("UPDATE instruments SET source = 'manual' WHERE source = 'tinvest'")

    op.drop_table('deleted_imports')
    with op.batch_alter_table('accounts', schema=None) as b:
        for c in ('last_sync_info', 'last_sync_at', 'sync_from', 'api_enabled', 'tinvest_account_id'):
            b.drop_column(c)
    with op.batch_alter_table('cash_flows', schema=None) as b:
        b.drop_index(b.f('ix_cash_flows_external_id'))
        b.drop_column('external_id')
    with op.batch_alter_table('instruments', schema=None) as b:
        for c in ('point_value', 'lot', 'class_code', 'figi', 'tinvest_uid'):
            b.drop_column(c)


def downgrade() -> None:
    with op.batch_alter_table('instruments', schema=None) as b:
        b.add_column(sa.Column('tinvest_uid', sa.String(length=64), nullable=True))
        b.add_column(sa.Column('figi', sa.String(length=32), nullable=True))
        b.add_column(sa.Column('class_code', sa.String(length=32), nullable=True))
        b.add_column(sa.Column('lot', sa.Integer(), nullable=True))
        b.add_column(sa.Column('point_value', sa.Float(), nullable=True))
    with op.batch_alter_table('cash_flows', schema=None) as b:
        b.add_column(sa.Column('external_id', sa.String(length=64), nullable=True))
        b.create_index(b.f('ix_cash_flows_external_id'), ['external_id'], unique=False)
    with op.batch_alter_table('accounts', schema=None) as b:
        b.add_column(sa.Column('tinvest_account_id', sa.String(length=64), nullable=True))
        b.add_column(sa.Column('api_enabled', sa.Boolean(), server_default='0', nullable=False))
        b.add_column(sa.Column('sync_from', sa.Date(), nullable=True))
        b.add_column(sa.Column('last_sync_at', sa.DateTime(), nullable=True))
        b.add_column(sa.Column('last_sync_info', sa.JSON(), nullable=True))
    op.create_table('deleted_imports',
    sa.Column('hash', sa.String(length=64), nullable=False),
    sa.Column('deleted_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.PrimaryKeyConstraint('hash')
    )
