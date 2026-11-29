"""Persist Google inactivity across restarts and upgrades."""
from alembic import op
import sqlalchemy as sa

revision = '0035_google_activity'
down_revision = '0034_recipient_investigations'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('external_connections', sa.Column('last_used_at', sa.DateTime(), nullable=True))
    op.add_column('external_connections', sa.Column('requested_capabilities', sa.JSON(), nullable=False, server_default='[]'))
    # Existing grants get one initial grace period. Subsequent updates never
    # reset it, and no credential references or scopes are changed.
    op.execute("UPDATE external_connections SET last_used_at = CURRENT_TIMESTAMP WHERE status IN ('CONNECTED', 'PARTIAL')")


def downgrade():
    op.drop_column('external_connections', 'requested_capabilities')
    op.drop_column('external_connections', 'last_used_at')
