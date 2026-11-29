from alembic import context
from sqlalchemy import create_engine, pool, text
from sqlmodel import SQLModel

from app import models  # noqa: F401
from app.config import Settings


def run_migrations() -> None:
    settings = context.config.attributes.get("settings")
    if not isinstance(settings, Settings):
        settings = Settings()  # type: ignore[call-arg]
        context.config.attributes["settings"] = settings
    engine = create_engine(
        settings.sqlalchemy_url,
        poolclass=pool.NullPool,
        connect_args={"connect_timeout": 3},
        hide_parameters=True,
    )
    try:
        with engine.begin() as connection:
            # Read the revision only after other startup or CLI migrations commit.
            connection.execute(
                text(
                    "SELECT pg_advisory_xact_lock(hashtextextended('fints-actual-sync:migrate', 0))"
                )
            )
            context.configure(connection=connection, target_metadata=SQLModel.metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
