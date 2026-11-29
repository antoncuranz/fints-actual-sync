from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from app import consorsbank
from app.consorsbank import Consorsbank
from app.contracts import Approval, BankCredentials

DAY = date(2026, 4, 10)
CREDENTIALS = BankCredentials("bank-user", "bank-pin", "customer")


class Challenge:
    challenge = "Approve in Consorsbank"
    decoupled = True

    @classmethod
    def from_data(cls, data):
        assert data == b"challenge"
        challenge = cls()
        challenge.decoupled = False
        return challenge

    def get_data(self):
        return b"challenge"


@pytest.fixture
def client(monkeypatch):
    client = MagicMock()
    constructor = Mock(return_value=client)
    client.init_tan_response = None
    client.get_current_tan_mechanism.return_value = None
    client.get_sepa_accounts.return_value = [SimpleNamespace(iban="DE001")]
    client.get_transactions.return_value = []
    client.deconstruct.return_value = b"client"
    client.pause_dialog.return_value = b"dialog"
    monkeypatch.setattr(consorsbank, "FinTS3PinTanClient", constructor)
    monkeypatch.setattr(consorsbank, "NeedTANResponse", Challenge)
    return client, constructor


def test_uses_consorsbank_and_mechanism_901(client):
    fake, constructor = client
    assert Consorsbank("product", "1.0").start(CREDENTIALS, "DE001", DAY, None) == []
    kwargs = constructor.call_args.kwargs
    assert kwargs["bank_identifier"] == "76030080"
    assert kwargs["server"] == "https://brokerage-hbci.consorsbank.de/hbci"
    assert kwargs["force_twostep_tan"] == {"HKKAZ", "HKSAL"}
    fake.fetch_tan_mechanisms.assert_called_once()
    fake.set_tan_mechanism.assert_called_once_with("901")
    fake.connection.session.close.assert_called_once()


def test_login_approval_can_be_followed_by_transaction_approval(client):
    fake, constructor = client
    adapter = Consorsbank("product", "1.0")
    fake.init_tan_response = Challenge()
    first = adapter.start(CREDENTIALS, "DE001", DAY, None)
    assert isinstance(first, Approval) and first.resume_transaction_fetch
    fake.get_transactions.assert_not_called()

    fake.send_tan.return_value = []
    fake.get_transactions.return_value = Challenge()
    second = adapter.resume(CREDENTIALS, first, "DE001", DAY, None)
    assert isinstance(second, Approval) and not second.resume_transaction_fetch
    assert constructor.call_args.kwargs["from_data"] == b"client"
    fake.resume_dialog.assert_called_with(b"dialog")
    fake.get_transactions.assert_called_once_with(
        fake.get_sepa_accounts.return_value[0], DAY, None
    )
    challenge, tan = fake.send_tan.call_args.args
    assert challenge.decoupled and tan == ""


def test_repeated_decoupled_challenge_is_persistable(client):
    fake, _ = client
    fake.send_tan.return_value = Challenge()
    current = Approval("Pending", b"client", b"dialog", b"challenge", False)
    result = Consorsbank("product", "1.0").resume(
        CREDENTIALS, current, "DE001", DAY, None
    )
    assert isinstance(result, Approval) and result.approval_state == b"challenge"


def test_discovery_resumes_login_approval_and_lists_accounts(client):
    fake, _ = client
    adapter = Consorsbank("product", "1.0")
    fake.init_tan_response = Challenge()
    approval = adapter.discover(CREDENTIALS)
    assert isinstance(approval, Approval)
    fake.send_tan.return_value = None
    assert adapter.discover(CREDENTIALS, approval) == [{"id": "DE001", "name": "DE001"}]


def test_discovery_handles_account_lookup_approval(client):
    fake, _ = client
    fake.get_sepa_accounts.return_value = Challenge()
    adapter = Consorsbank("product", "1.0")
    approval = adapter.discover(CREDENTIALS)
    assert isinstance(approval, Approval) and not approval.resume_transaction_fetch
    fake.send_tan.return_value = [SimpleNamespace(iban="DE001")]
    assert adapter.discover(CREDENTIALS, approval) == [{"id": "DE001", "name": "DE001"}]


def test_typed_tan_resumes_discovery(client):
    fake, _ = client
    fake.init_tan_response = Challenge()
    fake.init_tan_response.decoupled = False
    adapter = Consorsbank("product", "1.0")
    approval = adapter.discover(CREDENTIALS)
    assert isinstance(approval, Approval) and not approval.decoupled
    fake.send_tan.return_value = None
    assert adapter.discover(CREDENTIALS, approval, "123456789") == [
        {"id": "DE001", "name": "DE001"}
    ]
    challenge, tan = fake.send_tan.call_args.args
    assert not challenge.decoupled and tan == "123456789"


def test_normalizes_integer_cents_and_preserves_reference():
    result = Consorsbank._normalize(
        SimpleNamespace(
            data={
                "amount": "-12,34",
                "date": DAY,
                "applicant_name": "ACME",
                "purpose": "Invoice",
                "bank_reference": "ref-123",
            }
        )
    )
    assert (result.date, result.amount, result.reference, result.notes) == (
        "2026-04-10",
        -1234,
        "ref-123",
        "Invoice",
    )
