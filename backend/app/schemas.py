from datetime import date, datetime
from typing import Annotated, Self

from pydantic import (
    BaseModel,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.models import RunStatus

Label = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
]
BankID = Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)]
ActualID = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,255}$")]


class ConnectionInput(BaseModel):
    name: Label
    user_id: Label
    customer_id: BankID = ""
    pin: Annotated[SecretStr, Field(min_length=1, max_length=255)] | None = None


class BudgetUnlock(BaseModel):
    actual_budget_id: ActualID
    # Omitted keeps the existing password when editing. An empty string clears it.
    password: Annotated[SecretStr, Field(max_length=512)] | None = None


class MappingInput(BudgetUnlock):
    bank_account_iban: str
    actual_account_id: ActualID

    @field_validator("bank_account_iban")
    @classmethod
    def normalize_iban(cls, value: str) -> str:
        iban = "".join(value.upper().split())
        if (
            len(iban) != 22
            or not iban.startswith("DE")
            or not iban[2:].isascii()
            or not iban[2:].isdigit()
        ):
            raise ValueError("Enter a German IBAN")
        return iban


class DateRange(BaseModel):
    start_date: date | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("End date must be on or after start date")
        return self


class RunView(BaseModel):
    id: int
    mapping_id: int
    status: RunStatus
    started_at: datetime
    finished_at: datetime | None
    expires_at: datetime | None
    start_date: date
    end_date: date | None
    challenge_text: str
    approval_decoupled: bool = True
    error: str
    imported: int
    updated: int


class MappingView(BaseModel):
    id: int
    bank_account_iban: str
    actual_budget_id: str
    actual_budget_name: str
    actual_account_id: str
    actual_account_name: str
    has_encryption_password: bool
    last_run: RunView | None


class ConnectionView(BaseModel):
    id: int
    name: str
    user_id: str
    customer_id: str
    has_pin: bool
    mappings: list[MappingView]


class Dashboard(BaseModel):
    username: str
    connections: list[ConnectionView]


class Option(BaseModel):
    id: str
    name: str


class ScheduledResult(BaseModel):
    mapping_id: int
    status: str
    imported: int = 0
    session_id: int | None = None
    error: str | None = None


class ScheduledResults(BaseModel):
    results: list[ScheduledResult]
