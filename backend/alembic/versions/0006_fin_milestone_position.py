"""Порядок этапов цели по капиталу

Revision ID: 0006
Revises: 0005
Create Date: 2026-10-04 13:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('fin_milestones', schema=None) as batch_op:
        batch_op.add_column(sa.Column('position', sa.Integer(), server_default='0', nullable=False))
    # уже заведённые этапы — в порядке возрастания суммы, как они стояли на пути
    op.execute("UPDATE fin_milestones SET position = (SELECT COUNT(*) FROM fin_milestones m "
               "WHERE m.target < fin_milestones.target OR (m.target = fin_milestones.target AND m.id < fin_milestones.id))")


def downgrade() -> None:
    with op.batch_alter_table('fin_milestones', schema=None) as batch_op:
        batch_op.drop_column('position')
