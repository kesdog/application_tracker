"""Pack small personal changes into durable encrypted network batches."""
from alembic import op
import sqlalchemy as sa

revision = '0038_personal_batches'
down_revision = '0037_personal_sync'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('personal_sync_events', sa.Column('batch_id', sa.String(36)))
    op.create_index('ix_personal_sync_events_batch', 'personal_sync_events', ['batch_id'])
    op.create_table('personal_sync_batches', sa.Column('batch_id', sa.String(36), primary_key=True),
        sa.Column('ciphertext', sa.LargeBinary(), nullable=False), sa.Column('uploaded', sa.Boolean(), nullable=False))
    op.create_index('ix_personal_sync_batches_uploaded', 'personal_sync_batches', ['uploaded'])
    # The pre-release per-record journal is complete locally. Republish its same
    # logical event IDs in bundles; preserve all previous cloud files for recovery.
    op.execute('UPDATE personal_sync_events SET uploaded=0')
    op.execute('DELETE FROM personal_sync_inbox')


def downgrade():
    op.drop_table('personal_sync_batches')
    op.drop_index('ix_personal_sync_events_batch', 'personal_sync_events')
    with op.batch_alter_table('personal_sync_events') as table:
        table.drop_column('batch_id')
