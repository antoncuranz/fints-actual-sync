import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.config import Settings


@pytest.fixture
def database(monkeypatch):
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests.")
    schema = f"sync_test_{uuid4().hex}"
    root = create_engine(database_url)
    url = make_url(database_url).update_query_dict(
        {"options": f"-csearch_path={schema}"}
    )
    values = {
        "DATABASE_URL": url.render_as_string(hide_password=False),
        "FERNET_KEY": Fernet.generate_key().decode(),
        "FINTS_PRODUCT_ID": "test",
        "ACTUAL_API_URL": "http://actual.invalid",
        "ACTUAL_API_KEY": "shared-api-key",
        "USER_BUDGETS": '{"alice":["alice-budget"],"bob":["bob-budget"]}',
        "SERVICE_TOKEN": "test-service",
        "MIGRATION_OWNER": "alice",
        "DEV_USER": "",
        "WEBHOOK_URL": "",
        "BASE_URL": "https://sync.example",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    with root.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        yield Settings()
    finally:
        with root.begin() as connection:
            connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        root.dispose()


@pytest.fixture
def migrated(database):
    command.upgrade(Config("alembic.ini"), "head")
    return database
