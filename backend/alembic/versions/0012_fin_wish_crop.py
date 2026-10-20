"""Цели-покупки: рамка кадрирования фото

Revision ID: 0012
Revises: 0011
Create Date: 2026-10-21 12:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('fin_wishes') as b:
        b.add_column(sa.Column('photo_crop', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('fin_wishes') as b:
        b.drop_column('photo_crop')
