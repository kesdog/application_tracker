"""Existing connected workspaces synchronize personal data automatically."""
from alembic import op

revision = '0040_automatic_workspace_sync'
down_revision = '0039_letter_sync'
branch_labels = None
depends_on = None


def upgrade():
    # One person's workspace is shared across their devices, including old APKs
    # which previously left this per-device switch off during enrollment.
    op.execute('UPDATE personal_sync_settings SET enabled=1')


def downgrade():
    # Never silently pause a workspace or discard its synchronized history.
    pass
