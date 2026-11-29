"""Store private reusable CVs and cover letters in the workspace backup."""
from alembic import op
import sqlalchemy as sa

revision = '0032_library_documents'
down_revision = '0031_mail_sender_filters'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'library_documents',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('type', sa.Enum('CV', 'COVER_LETTER', native_enum=False, create_constraint=True,
                                  name='library_document_type'), nullable=False),
        sa.Column('filename', sa.String(500), nullable=False),
        sa.Column('size_bytes', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('truncated', sa.Boolean(), nullable=False),
        sa.Column('sha256', sa.String(64), nullable=False),
        sa.Column('content', sa.LargeBinary(), nullable=False),
        sa.Column('extracted_text', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )


def downgrade():
    op.drop_table('library_documents')
