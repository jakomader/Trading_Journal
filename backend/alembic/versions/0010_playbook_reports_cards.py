"""Безубыток и обновления сделки, правила сопровождения и версии сетапа, карточки дня/недели, отчёты периодов,
правила проп-фирм, аннулирование плана

Revision ID: 0010
Revises: 0009
Create Date: 2026-10-09 14:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('accounts', schema=None) as b:
        b.add_column(sa.Column('prop_max_loss', sa.Float(), nullable=True))
        b.add_column(sa.Column('prop_max_loss_kind', sa.String(length=16), nullable=True))
        b.add_column(sa.Column('prop_target', sa.Float(), nullable=True))
        b.add_column(sa.Column('prop_min_days', sa.Integer(), nullable=True))
        b.add_column(sa.Column('prop_daily_loss', sa.Float(), nullable=True))
        b.add_column(sa.Column('prop_tz', sa.String(length=48), nullable=True))
        b.add_column(sa.Column('prop_day_start', sa.Integer(), nullable=True))
    with op.batch_alter_table('setups', schema=None) as b:
        b.add_column(sa.Column('manage_rules', sa.JSON(), nullable=True))
        b.add_column(sa.Column('version', sa.Integer(), server_default='1', nullable=False))
        b.add_column(sa.Column('history', sa.JSON(), nullable=True))
    with op.batch_alter_table('trades', schema=None) as b:
        b.add_column(sa.Column('manage_checklist', sa.JSON(), nullable=True))
        b.add_column(sa.Column('checklist_reasons', sa.JSON(), nullable=True))
        b.add_column(sa.Column('setup_version', sa.Integer(), nullable=True))
        b.add_column(sa.Column('breakeven_at', sa.DateTime(), nullable=True))
    with op.batch_alter_table('notes', schema=None) as b:
        b.add_column(sa.Column('void_reason', sa.Text(), nullable=True))
    op.create_table('trade_updates',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('trade_id', sa.Integer(), nullable=False),
        sa.Column('at', sa.DateTime(), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(['trade_id'], ['trades.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'))
    op.create_index('ix_trade_updates_trade_id', 'trade_updates', ['trade_id'])
    op.create_table('review_cards',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=8), nullable=False),
        sa.Column('start', sa.Date(), nullable=False),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.Column('trade_grades', sa.JSON(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('kind', 'start', name='uq_review_card_kind_start'))
    op.create_index('ix_review_cards_start', 'review_cards', ['start'])
    op.create_table('period_reports',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=8), nullable=False),
        sa.Column('start', sa.Date(), nullable=False),
        sa.Column('conclusions_html', sa.Text(), nullable=False),
        sa.Column('conclusions_text', sa.Text(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('kind', 'start', name='uq_period_report_kind_start'))


def downgrade() -> None:
    op.drop_table('period_reports')
    op.drop_index('ix_review_cards_start', 'review_cards')
    op.drop_table('review_cards')
    op.drop_index('ix_trade_updates_trade_id', 'trade_updates')
    op.drop_table('trade_updates')
    with op.batch_alter_table('notes', schema=None) as b:
        b.drop_column('void_reason')
    with op.batch_alter_table('trades', schema=None) as b:
        for c in ('breakeven_at', 'setup_version', 'checklist_reasons', 'manage_checklist'):
            b.drop_column(c)
    with op.batch_alter_table('setups', schema=None) as b:
        for c in ('history', 'version', 'manage_rules'):
            b.drop_column(c)
    with op.batch_alter_table('accounts', schema=None) as b:
        for c in ('prop_day_start', 'prop_tz', 'prop_daily_loss', 'prop_min_days', 'prop_target', 'prop_max_loss_kind', 'prop_max_loss'):
            b.drop_column(c)
