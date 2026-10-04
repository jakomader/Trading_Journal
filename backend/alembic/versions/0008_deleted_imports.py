"""Удалённые импортированные сделки — чтобы не импортировать их снова

Revision ID: 0008
Revises: 0007
Create Date: 2026-10-04 15:30:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('deleted_imports',
    sa.Column('hash', sa.String(length=64), nullable=False),
    sa.Column('deleted_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.PrimaryKeyConstraint('hash')
    )


def downgrade() -> None:
    op.drop_table('deleted_imports')
