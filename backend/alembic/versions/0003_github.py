"""GitHub repository link on projects, issue reference on tasks

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-18 16:40:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.add_column(sa.Column('github_repo', sa.String(length=200), nullable=False, server_default=''))
        batch_op.add_column(sa.Column('github_sync', sa.Boolean(), nullable=False, server_default=sa.true()))
    with op.batch_alter_table('tasks', schema=None) as batch_op:
        batch_op.add_column(sa.Column('github_ref', sa.String(length=220), nullable=True))
        batch_op.create_index('ix_tasks_github_ref', ['github_ref'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('tasks', schema=None) as batch_op:
        batch_op.drop_index('ix_tasks_github_ref')
        batch_op.drop_column('github_ref')
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.drop_column('github_sync')
        batch_op.drop_column('github_repo')
