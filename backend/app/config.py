from functools import cached_property
from typing import Self
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    database_url: str
    fernet_key: SecretStr
    fints_product_id: str
    fints_product_version: str = "1.0"
    actual_api_url: str = "http://localhost:5007"
    actual_api_key: SecretStr
    user_budgets: dict[str, list[str]]
    # Only the migration reads this. Set it to the existing operator's login.
    migration_owner: str = ""
    base_url: str = "http://localhost:3000"
    service_token: SecretStr = SecretStr("")
    allow_unauthenticated_internal_sync: bool = False
    tan_session_timeout_minutes: int = 15
    dev_user: str = ""
    webhook_url: str = ""
    webhook_token: SecretStr = SecretStr("")

    @cached_property
    def cipher(self) -> Fernet:
        return Fernet(self.fernet_key.get_secret_value().encode())

    @property
    def sqlalchemy_url(self) -> str:
        for prefix in ("postgres://", "postgresql://"):
            if self.database_url.startswith(prefix):
                return self.database_url.replace(prefix, "postgresql+psycopg://", 1)
        return self.database_url

    @model_validator(mode="after")
    def validate_config(self) -> Self:
        if not self.sqlalchemy_url.startswith("postgresql+psycopg://"):
            raise ValueError("DATABASE_URL must point to PostgreSQL")
        if (
            not self.actual_api_key.get_secret_value()
            or not self.fints_product_id.strip()
        ):
            raise ValueError("ACTUAL_API_KEY and FINTS_PRODUCT_ID are required")
        if self.tan_session_timeout_minutes < 1:
            raise ValueError("TAN_SESSION_TIMEOUT_MINUTES must be positive")
        for url in (self.actual_api_url, self.base_url, self.webhook_url):
            if url and (
                urlsplit(url).scheme not in {"http", "https"}
                or not urlsplit(url).hostname
            ):
                raise ValueError("Configure URLs using HTTP or HTTPS")
        if not self.user_budgets or any(not user.strip() for user in self.user_budgets):
            raise ValueError("USER_BUDGETS must map login names to allowed budget IDs")
        return self
