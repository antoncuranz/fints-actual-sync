from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class BankCredentials:
    user_id: str
    pin: str
    customer_id: str = ""


@dataclass(frozen=True)
class Approval:
    challenge_text: str
    client_state: bytes
    dialog_state: bytes
    approval_state: bytes
    resume_transaction_fetch: bool
    decoupled: bool = True


@dataclass(frozen=True)
class Transaction:
    date: str
    amount: int
    payee: str
    reference: str
    notes: str


class UpstreamError(Exception):
    def __init__(self, detail: str, service: Literal["bank", "actual"]):
        super().__init__(detail)
        self.service = service
