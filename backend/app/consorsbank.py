from datetime import date
from decimal import Decimal
from functools import partial
from typing import Any

from fints.client import FinTS3PinTanClient, NeedTANResponse

from app.contracts import Approval, BankCredentials, Transaction, UpstreamError

BANK_CODE = "76030080"
BANK_URL = "https://brokerage-hbci.consorsbank.de/hbci"


class Consorsbank:
    def __init__(self, product_id: str, product_version: str):
        self.product_id = product_id
        self.product_version = product_version

    def _create_client(
        self, credentials: BankCredentials, from_data: bytes | None = None
    ) -> Any:
        client = FinTS3PinTanClient(
            bank_identifier=BANK_CODE,
            user_id=credentials.user_id,
            pin=credentials.pin,
            server=BANK_URL,
            customer_id=credentials.customer_id or credentials.user_id,
            force_twostep_tan={"HKKAZ", "HKSAL"},
            product_id=self.product_id,
            product_version=self.product_version,
            from_data=from_data,
        )
        client.connection.session.post = partial(
            client.connection.session.post, timeout=(5, 20), allow_redirects=False
        )
        return client

    def start(
        self,
        credentials: BankCredentials,
        iban: str,
        start_date: date,
        end_date: date | None,
    ) -> list[Transaction] | Approval:
        client = self._create_client(credentials)
        try:
            if not client.get_current_tan_mechanism():
                client.fetch_tan_mechanisms()
            client.set_tan_mechanism("901")
            with client:
                if isinstance(client.init_tan_response, NeedTANResponse):
                    return self._approval(
                        client, client.init_tan_response, resume_fetch=True
                    )
                return self._fetch(client, iban, start_date, end_date)
        except UpstreamError:
            raise
        except Exception as exc:
            raise self._bank_error(exc) from exc
        finally:
            client.connection.session.close()

    def discover(
        self,
        credentials: BankCredentials,
        approval: Approval | None = None,
        tan: str = "",
    ) -> Any:
        client = self._create_client(
            credentials, from_data=approval.client_state if approval else None
        )
        try:
            if approval:
                challenge = NeedTANResponse.from_data(approval.approval_state)
                challenge.decoupled = approval.decoupled
                with client.resume_dialog(approval.dialog_state):
                    result = client.send_tan(challenge, tan)
                    if isinstance(result, NeedTANResponse):
                        return self._approval(
                            client, result, approval.resume_transaction_fetch
                        )
                    if approval.resume_transaction_fetch:
                        result = client.get_sepa_accounts()
                    return self._discovery_result(client, result)
            if not client.get_current_tan_mechanism():
                client.fetch_tan_mechanisms()
            client.set_tan_mechanism("901")
            with client:
                if isinstance(client.init_tan_response, NeedTANResponse):
                    return self._approval(client, client.init_tan_response, True)
                return self._discovery_result(client, client.get_sepa_accounts())
        except UpstreamError:
            raise
        except Exception as exc:
            raise self._bank_error(exc) from exc
        finally:
            client.connection.session.close()

    def _discovery_result(self, client: Any, result: Any) -> Any:
        if isinstance(result, NeedTANResponse):
            return self._approval(client, result, False)
        return [
            {"id": account.iban, "name": account.iban}
            for account in result
            if account.iban
        ]

    def resume(
        self,
        credentials: BankCredentials,
        approval: Approval,
        iban: str,
        start_date: date,
        end_date: date | None,
        tan: str = "",
    ) -> list[Transaction] | Approval:
        client = self._create_client(credentials, from_data=approval.client_state)
        try:
            challenge = NeedTANResponse.from_data(approval.approval_state)
            # The pinned library's serialized challenge omits this flag.
            challenge.decoupled = approval.decoupled
            with client.resume_dialog(approval.dialog_state):
                result = client.send_tan(challenge, tan)
                if isinstance(result, NeedTANResponse):
                    return self._approval(
                        client, result, approval.resume_transaction_fetch
                    )
                if approval.resume_transaction_fetch:
                    return self._fetch(client, iban, start_date, end_date)
                return [self._normalize(tx) for tx in result]
        except UpstreamError:
            raise
        except Exception as exc:
            raise self._bank_error(exc) from exc
        finally:
            client.connection.session.close()

    def _fetch(
        self, client: Any, iban: str, start_date: date, end_date: date | None
    ) -> list[Transaction] | Approval:
        accounts = client.get_sepa_accounts()
        if isinstance(accounts, NeedTANResponse):
            raise UpstreamError(
                "Consorsbank requested additional approval during card lookup.", "bank"
            )
        account = next((account for account in accounts if account.iban == iban), None)
        if account is None:
            raise UpstreamError(
                "Consorsbank did not find that IBAN for this login.", "bank"
            )
        result = client.get_transactions(account, start_date, end_date)
        if isinstance(result, NeedTANResponse):
            return self._approval(client, result, resume_fetch=False)
        return [self._normalize(tx) for tx in result]

    def _approval(self, client: Any, response: Any, resume_fetch: bool) -> Approval:
        return Approval(
            challenge_text=response.challenge
            or (
                "Approve the request in the Consorsbank app."
                if response.decoupled
                else "Enter the TAN from your Consorsbank app."
            ),
            client_state=client.deconstruct(including_private=True),
            dialog_state=client.pause_dialog(),
            approval_state=response.get_data(),
            resume_transaction_fetch=resume_fetch,
            decoupled=bool(response.decoupled),
        )

    @staticmethod
    def _bank_error(exc: Exception) -> UpstreamError:
        message = str(exc).lower()
        if any(
            word in message for word in ("auth", "pin", "password", "locked", "9931")
        ):
            return UpstreamError(
                "Consorsbank rejected the login. Check your credentials.", "bank"
            )
        return UpstreamError(
            "Consorsbank could not complete the request. Try syncing again.", "bank"
        )

    @staticmethod
    def _normalize(tx: Any) -> Transaction:
        data = tx.data
        if hasattr(data, "data"):
            data = data.data
        amount = data["amount"]
        amount = amount.amount if hasattr(amount, "amount") else amount
        booked = data["date"]
        return Transaction(
            date=booked.isoformat() if isinstance(booked, date) else str(booked),
            amount=round(Decimal(str(amount).replace(",", ".")) * 100),
            payee=data.get("applicant_name") or "",
            reference=data.get("bank_reference") or data.get("transaction_id") or "",
            notes=data.get("purpose") or "",
        )
