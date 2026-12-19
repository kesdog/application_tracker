"""Persist incremental document channel positions between app launches."""
from alembic import op
import sqlalchemy as sa

revision = '0041_sync_channel_cursors'
down_revision = '0040_automatic_workspace_sync'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('personal_sync_batches', sa.Column('channel', sa.String(20), nullable=False, server_default='personal'))
    op.create_table('sync_channel_cursors',
        sa.Column('channel', sa.String(40), primary_key=True),
        sa.Column('workspace_id', sa.String(36), nullable=False),
        sa.Column('cursor', sa.String(2048), nullable=False))


def downgrade():
    op.drop_table('sync_channel_cursors')
    op.drop_column('personal_sync_batches', 'channel')
