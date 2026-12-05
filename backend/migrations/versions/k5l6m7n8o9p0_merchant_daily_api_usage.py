"""Add daily API usage counter fields to merchants."""

from alembic import op


revision = "k5l6m7n8o9p0"
down_revision = "j4k5l6m7n8o9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE merchants "
        "ADD COLUMN IF NOT EXISTS api_requests_today INTEGER NOT NULL DEFAULT 0"
    )
    op.execute(
        "ALTER TABLE merchants "
        "ADD COLUMN IF NOT EXISTS api_requests_date DATE NULL"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE merchants DROP COLUMN IF EXISTS api_requests_date")
    op.execute("ALTER TABLE merchants DROP COLUMN IF EXISTS api_requests_today")
