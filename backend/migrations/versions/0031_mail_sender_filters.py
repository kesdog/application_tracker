"""Save Gmail sender filters and classify previously reviewed messages."""
from alembic import op
import sqlalchemy as sa

revision = '0031_mail_sender_filters'
down_revision = '0030_recipient_queue_controls'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('mail_import_receipts', sa.Column('sender', sa.String(254)))
    op.add_column('mail_sync_boundaries', sa.Column('query_version', sa.Integer(), server_default='0', nullable=False))
    op.create_table('mail_sender_filters',
                    sa.Column('account', sa.String(64), primary_key=True),
                    sa.Column('sender', sa.String(254), primary_key=True),
                    sa.Column('kind', sa.String(12), nullable=False),
                    sa.Column('backfill_done', sa.Boolean(), nullable=False),
                    sa.Column('updated_at', sa.DateTime(), nullable=False))


def downgrade():
    op.drop_table('mail_sender_filters')
    op.drop_column('mail_sync_boundaries', 'query_version')
    op.drop_column('mail_import_receipts', 'sender')
