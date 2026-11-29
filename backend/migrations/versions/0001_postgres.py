from typing import cast

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from app.config import Settings
from app.legacy import validate_legacy

revision = "0001_postgres"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    db = op.get_bind()
    if sa.inspect(db).has_table("bank_connections"):
        migrate_django()
    else:
        create_connections()
    if not sa.inspect(db).has_table("webhook_config"):
        create_webhook()

    op.create_index("ix_bank_connections_owner", "bank_connections", ["owner"])
    op.create_index("ix_bank_connections_user_id", "bank_connections", ["user_id"])
    op.create_table(
        "sync_runs",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column(
            "mapping_id",
            sa.BigInteger,
            sa.ForeignKey("account_mappings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("start_date", sa.Date, nullable=False),
        sa.Column("end_date", sa.Date),
        sa.Column("challenge_text", sa.Text, nullable=False),
        sa.Column("client_state", sa.LargeBinary),
        sa.Column("dialog_state", sa.LargeBinary),
        sa.Column("approval_state", sa.LargeBinary),
        sa.Column("resume_transaction_fetch", sa.Boolean, nullable=False),
        sa.Column("error", sa.Text, nullable=False),
        sa.Column("imported", sa.Integer, nullable=False),
        sa.Column("updated", sa.Integer, nullable=False),
    )
    op.create_index("ix_sync_runs_mapping_latest", "sync_runs", ["mapping_id", "id"])


def create_webhook() -> None:
    op.create_table(
        "webhook_config",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("url", sa.String(200), nullable=False),
        sa.Column("body_template", sa.Text, nullable=False),
        sa.Column("method", sa.String(10), nullable=False),
        sa.Column("headers", JSONB, nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False),
    )


def create_connections() -> None:
    op.create_table(
        "bank_connections",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("owner", sa.String(255), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("customer_id", sa.String(255), nullable=False),
        sa.Column("pin", sa.Text, nullable=False),
    )
    op.create_table(
        "account_mappings",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column(
            "connection_id",
            sa.BigInteger,
            sa.ForeignKey("bank_connections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("bank_account_iban", sa.String(34), nullable=False),
        sa.Column("actual_budget_id", sa.String(255), nullable=False),
        sa.Column("actual_account_id", sa.String(255), nullable=False),
        sa.Column("actual_budget_name", sa.String(255), nullable=False),
        sa.Column("actual_account_name", sa.String(255), nullable=False),
        sa.Column("budget_encryption_password", sa.Text, nullable=False),
    )
    op.create_index(
        "ix_account_mappings_connection_id", "account_mappings", ["connection_id"]
    )


def migrate_django() -> None:
    # Validate before changing the live schema. Keep existing ciphertext verbatim.
    db = op.get_bind()
    config = op.get_context().config
    assert config is not None
    settings = cast(Settings, config.attributes["settings"])
    connections = db.execute(
        sa.text("SELECT blz, url, pin FROM bank_connections")
    ).all()
    mappings = db.execute(
        sa.text(
            "SELECT actual_budget_id, budget_encryption_password FROM account_mappings"
        )
    ).all()
    owner = validate_legacy(settings, connections, mappings)

    op.add_column("bank_connections", sa.Column("owner", sa.String(255)))
    db.execute(sa.text("UPDATE bank_connections SET owner = :owner"), {"owner": owner})
    op.alter_column("bank_connections", "owner", nullable=False)
    op.alter_column("bank_connections", "pin", type_=sa.Text())
    op.drop_column("bank_connections", "blz")
    op.drop_column("bank_connections", "url")

    for field in ("actual_budget_name", "actual_account_name"):
        op.add_column(
            "account_mappings",
            sa.Column(field, sa.String(255), server_default="", nullable=False),
        )
        op.alter_column("account_mappings", field, server_default=None)
    op.alter_column("account_mappings", "budget_encryption_password", type_=sa.Text())
    for fk in sa.inspect(db).get_foreign_keys("account_mappings"):
        if fk["constrained_columns"] == ["connection_id"] and fk["name"]:
            op.drop_constraint(fk["name"], "account_mappings", type_="foreignkey")
    op.create_foreign_key(
        "fk_account_mappings_connection",
        "account_mappings",
        "bank_connections",
        ["connection_id"],
        ["id"],
        ondelete="CASCADE",
    )
    index_name = "ix_account_mappings_connection_id"
    indexes = sa.inspect(db).get_indexes("account_mappings")
    for index in indexes:
        name = index["name"]
        if (
            name
            and index["column_names"] == ["connection_id"]
            and not index["unique"]
            and name != index_name
        ):
            op.drop_index(name, table_name="account_mappings")
    if not any(index["name"] == index_name for index in indexes):
        op.create_index(index_name, "account_mappings", ["connection_id"])
    # Old runs contained resumable library state that is incompatible with the new flow.
    if sa.inspect(db).has_table("import_sessions"):
        op.drop_table("import_sessions")


def downgrade() -> None:
    raise RuntimeError("Restore the pre-migration backup to roll back to Django.")
