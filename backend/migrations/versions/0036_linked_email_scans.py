"""Durable reconciliation of manually linked messages."""
from alembic import op
import sqlalchemy as sa

revision = '0036_linked_email_scans'
down_revision = '0035_google_activity'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('linked_email_scans',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('application_id', sa.String(36), sa.ForeignKey('applications.id'), nullable=False),
        sa.Column('message_id', sa.String(64), nullable=False),
        sa.Column('reference', sa.String(2048), nullable=False),
        sa.Column('mailbox_email', sa.String(320)),
        sa.Column('state', sa.String(24), nullable=False),
        sa.Column('error', sa.String(500)), sa.Column('evidence', sa.JSON()), sa.Column('result', sa.JSON()),
        sa.Column('application_revision', sa.Integer()), sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('next_attempt_at', sa.DateTime(), nullable=False),
        sa.Column('lease_token', sa.String(36)), sa.Column('lease_until', sa.DateTime()),
        sa.Column('created_at', sa.DateTime(), nullable=False), sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('application_id', 'message_id', name='uq_linked_email_message'))
    op.create_index('ix_linked_email_scans_application_id', 'linked_email_scans', ['application_id'])
    op.create_index('ix_linked_email_scans_state', 'linked_email_scans', ['state'])


def downgrade():
    op.drop_table('linked_email_scans')
