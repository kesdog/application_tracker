"""Opt-in encrypted CV and contact synchronization."""
from alembic import op
import sqlalchemy as sa

revision = '0037_personal_sync'
down_revision = '0036_linked_email_scans'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('personal_sync_settings', sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('enabled', sa.Boolean(), nullable=False), sa.Column('last_success', sa.String(40)),
        sa.Column('error', sa.String(300)), sa.CheckConstraint('id = 1', name='single_personal_sync_settings'))
    op.create_table('personal_sync_records', sa.Column('key', sa.String(80), primary_key=True),
        sa.Column('snapshot', sa.JSON(), nullable=False), sa.Column('heads', sa.JSON(), nullable=False),
        sa.Column('applied_heads', sa.JSON(), nullable=False), sa.Column('reason', sa.String(50)))
    op.create_table('personal_sync_events', sa.Column('event_id', sa.String(36), primary_key=True),
        sa.Column('record_key', sa.String(80), nullable=False), sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('ciphertext', sa.LargeBinary()), sa.Column('uploaded', sa.Boolean(), nullable=False))
    op.create_index('ix_personal_sync_events_record', 'personal_sync_events', ['record_key'])
    op.create_index('ix_personal_sync_events_pending', 'personal_sync_events', ['uploaded'])
    op.create_table('personal_sync_inbox', sa.Column('file_id', sa.String(255), primary_key=True),
        sa.Column('object_id', sa.String(36), nullable=False), sa.Column('digest', sa.String(64), nullable=False))


def downgrade():
    for table in ('personal_sync_inbox', 'personal_sync_events', 'personal_sync_records', 'personal_sync_settings'):
        op.drop_table(table)
