from datetime import UTC, date, datetime
from typing import Any, ClassVar, Literal

from sqlalchemy import BigInteger, Column, DateTime, Index, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

RunStatus = Literal[
    "running", "tan_required", "completed", "failed", "expired", "cancelled"
]


def now() -> datetime:
    return datetime.now(UTC)


class Connection(SQLModel, table=True):
    __tablename__: ClassVar[Any] = "bank_connections"

    id: int | None = Field(default=None, primary_key=True, sa_type=BigInteger)
    owner: str = Field(max_length=255, index=True)
    name: str = Field(max_length=255)
    user_id: str = Field(max_length=255, index=True)
    customer_id: str = Field(default="", max_length=255)
    pin: str = Field(sa_type=Text)


class Mapping(SQLModel, table=True):
    __tablename__: ClassVar[Any] = "account_mappings"

    id: int | None = Field(default=None, primary_key=True, sa_type=BigInteger)
    connection_id: int = Field(
        foreign_key="bank_connections.id",
        ondelete="CASCADE",
        index=True,
        sa_type=BigInteger,
    )
    bank_account_iban: str = Field(max_length=34)
    actual_budget_id: str = Field(max_length=255)
    actual_account_id: str = Field(max_length=255)
    actual_budget_name: str = Field(default="", max_length=255)
    actual_account_name: str = Field(default="", max_length=255)
    budget_encryption_password: str = Field(default="", sa_type=Text)


class Run(SQLModel, table=True):
    __tablename__: ClassVar[Any] = "sync_runs"
    __table_args__ = (Index("ix_sync_runs_mapping_latest", "mapping_id", "id"),)

    id: int | None = Field(default=None, primary_key=True, sa_type=BigInteger)
    mapping_id: int = Field(
        foreign_key="account_mappings.id", ondelete="CASCADE", sa_type=BigInteger
    )
    status: RunStatus = Field(default="running", sa_type=Text)
    started_at: datetime = Field(default_factory=now, sa_type=DateTime(timezone=True))
    finished_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    start_date: date
    end_date: date | None = None
    challenge_text: str = Field(default="", sa_type=Text)
    client_state: bytes | None = None
    dialog_state: bytes | None = None
    approval_state: bytes | None = None
    resume_transaction_fetch: bool = False
    approval_decoupled: bool = True
    error: str = Field(default="", sa_type=Text)
    imported: int = 0
    updated: int = 0


class WebhookConfig(SQLModel, table=True):
    __tablename__: ClassVar[Any] = "webhook_config"

    id: int | None = Field(default=None, primary_key=True, sa_type=BigInteger)
    url: str = Field(max_length=200)
    method: str = Field(max_length=10)
    body_template: str = Field(sa_type=Text)
    headers: dict[str, str] = Field(sa_column=Column(JSONB, nullable=False))
    enabled: bool
