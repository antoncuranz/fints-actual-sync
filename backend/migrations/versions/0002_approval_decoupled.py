"""Record whether bank approval requires a typed TAN."""

import sqlalchemy as sa
from alembic import op

revision = "0002_approval_decoupled"
down_revision = "0001_postgres"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sync_runs",
        sa.Column(
            "approval_decoupled", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
    )


def downgrade() -> None:
    op.drop_column("sync_runs", "approval_decoupled")
