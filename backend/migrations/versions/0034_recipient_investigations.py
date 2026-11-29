"""Durable crawler to agent recipient investigations."""
from alembic import op
import sqlalchemy as sa

revision = '0034_recipient_investigations'
down_revision = '0033_mail_classifier_version'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('recipient_investigations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('application_id', sa.String(36), sa.ForeignKey('applications.id'), unique=True, nullable=False),
        sa.Column('context', sa.JSON(), nullable=False),
        sa.Column('state', sa.String(32), nullable=False),
        sa.Column('evidence', sa.JSON(), nullable=False),
        sa.Column('observations', sa.JSON(), nullable=False),
        sa.Column('history', sa.JSON(), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('available_at', sa.DateTime(), nullable=False),
        sa.Column('lease_id', sa.String(36)), sa.Column('lease_owner', sa.String(80)),
        sa.Column('lease_until', sa.DateTime()), sa.Column('claimed_at', sa.DateTime()),
        sa.Column('result', sa.JSON()), sa.Column('error', sa.String(500)),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False), sa.Column('completed_at', sa.DateTime()))
    op.create_index('ix_recipient_investigations_state', 'recipient_investigations', ['state'])
    op.create_index('ix_recipient_investigations_available_at', 'recipient_investigations', ['available_at'])


def downgrade():
    op.drop_table('recipient_investigations')
