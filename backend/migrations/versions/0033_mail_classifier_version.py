"""Remember which pending mail reviews have been checked by the scanner."""
from alembic import op
import sqlalchemy as sa

revision = '0033_mail_classifier_version'
down_revision = '0032_library_documents'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('mail_import_receipts', sa.Column('scanner_version', sa.Integer(), server_default='0', nullable=False))


def downgrade():
    op.drop_column('mail_import_receipts', 'scanner_version')
