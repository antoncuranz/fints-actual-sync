"""Import a legacy Django SQLite database into a freshly migrated PostgreSQL database."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import create_engine, text
from sqlmodel import Session, col, select

from app.config import Settings
from app.legacy import validate_legacy
from app.models import Connection, Mapping, WebhookConfig


def import_database(path: Path, settings: Settings) -> None:
    # Read-only connection keeps the original SQLite database available for rollback.
    with closing(
        sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    ) as source:
        source.row_factory = sqlite3.Row
        connections = source.execute("SELECT * FROM bank_connections").fetchall()
        mappings = source.execute("SELECT * FROM account_mappings").fetchall()
        has_webhook = source.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'webhook_config'"
        ).fetchone()
        webhooks = (
            source.execute("SELECT * FROM webhook_config").fetchall()
            if has_webhook
            else []
        )

    owner = validate_legacy(
        settings,
        (SimpleNamespace(**row) for row in connections),
        (SimpleNamespace(**row) for row in mappings),
    )
    engine = create_engine(settings.sqlalchemy_url, hide_parameters=True)
    try:
        with Session(engine) as db, db.begin():
            db.execute(
                text(
                    "LOCK TABLE bank_connections, account_mappings, webhook_config IN EXCLUSIVE MODE"
                )
            )
            if any(
                db.exec(select(id_column).limit(1)).first() is not None
                for id_column in (
                    col(Connection.id),
                    col(Mapping.id),
                    col(WebhookConfig.id),
                )
            ):
                raise RuntimeError("Import requires an empty PostgreSQL database.")
            db.add_all(
                Connection(
                    id=row["id"],
                    owner=owner,
                    name=row["name"],
                    user_id=row["user_id"],
                    customer_id=row["customer_id"],
                    pin=row["pin"],
                )
                for row in connections
            )
            db.flush()
            db.add_all(
                Mapping(
                    id=row["id"],
                    connection_id=row["connection_id"],
                    bank_account_iban=row["bank_account_iban"],
                    actual_budget_id=row["actual_budget_id"],
                    actual_account_id=row["actual_account_id"],
                    budget_encryption_password=row["budget_encryption_password"],
                )
                for row in mappings
            )
            db.add_all(
                WebhookConfig(
                    id=row["id"],
                    url=row["url"],
                    method=row["method"],
                    body_template=row["body_template"],
                    headers=json.loads(row["headers"]),
                    enabled=bool(row["enabled"]),
                )
                for row in webhooks
            )
            db.flush()
            for table, rows in (
                ("bank_connections", connections),
                ("account_mappings", mappings),
                ("webhook_config", webhooks),
            ):
                if rows:
                    db.execute(
                        text(
                            "SELECT setval(pg_get_serial_sequence(:table, 'id'), :last_id)"
                        ),
                        {"table": table, "last_id": max(row["id"] for row in rows)},
                    )
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Path to the legacy db.sqlite3 file")
    args = parser.parse_args()
    import_database(args.source, Settings())  # type: ignore[call-arg]


if __name__ == "__main__":
    main()
