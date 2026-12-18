"""Durable encrypted motivation-letter app-data transfer."""
from alembic import op
import sqlalchemy as sa

revision = '0039_letter_sync'
down_revision = '0038_personal_batches'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('letter_sync_objects', sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('kind', sa.String(30), nullable=False), sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('digest', sa.String(64), nullable=False), sa.Column('ciphertext', sa.LargeBinary(), nullable=False),
        sa.Column('uploaded', sa.Boolean(), nullable=False), sa.Column('applied', sa.Boolean(), nullable=False),
        sa.Column('local_digest', sa.String(64)), sa.Column('source', sa.String(80)))
    op.create_index('ix_letter_sync_objects_uploaded', 'letter_sync_objects', ['uploaded'])
    op.create_table('letter_sync_inbox', sa.Column('file_id', sa.String(255), primary_key=True),
        sa.Column('object_id', sa.String(36), nullable=False), sa.Column('digest', sa.String(64), nullable=False))
    op.create_table('letter_sync_sources', sa.Column('key', sa.String(80), primary_key=True), sa.Column('digest', sa.String(64), nullable=False))


def downgrade():
    op.drop_table('letter_sync_sources')
    op.drop_table('letter_sync_inbox')
    op.drop_table('letter_sync_objects')
