from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

from app.contracts import Transaction, UpstreamError


@dataclass(frozen=True)
class Budget:
    id: str
    name: str
    encrypted: bool

    def require_password(self, password: str) -> None:
        # Actual HTTP API can reopen a cached budget without a password.
        if self.encrypted and not password:
            raise UpstreamError("Enter this budget's encryption password.", "actual")


class Actual:
    def __init__(self, client: httpx.Client):
        self.client = client

    def budgets(self) -> dict[str, Budget]:
        budgets: dict[str, Budget] = {}
        for entry in self._request("GET", "budgets"):
            budget_id = entry.get("groupId")
            if not budget_id:
                continue
            # Actual can return both a local copy and a remote record for one ID.
            previous = budgets.get(budget_id)
            encrypted = bool(entry.get("encryptKeyId")) or (
                previous is not None and previous.encrypted
            )
            budgets[budget_id] = Budget(budget_id, entry["name"], encrypted)
        return budgets

    def accounts(self, budget: Budget, password: str) -> dict[str, str]:
        budget.require_password(password)
        return {
            account["id"]: account["name"]
            for account in self._request(
                "GET", f"budgets/{quote(budget.id, safe='')}/accounts", password
            )
        }

    def import_transactions(
        self, budget: str, account: str, transactions: list[Transaction], password: str
    ) -> tuple[int, int]:
        if not transactions:
            return 0, 0
        if not password:
            selected = self.budgets().get(budget)
            if selected is None:
                raise UpstreamError("This budget is unavailable in Actual.", "actual")
            selected.require_password(password)
        payload = []
        for tx in transactions:
            item = {
                "account": account,
                "date": tx.date,
                "amount": tx.amount,
                "payee_name": tx.payee,
                "imported_payee": tx.payee,
                "cleared": True,
            }
            if tx.reference:
                item["imported_id"] = tx.reference
            if tx.notes:
                item["notes"] = tx.notes
            payload.append(item)
        result = self._request(
            "POST",
            f"budgets/{quote(budget, safe='')}/accounts/{quote(account, safe='')}/transactions/import",
            password,
            {"transactions": payload},
        )
        return len(result.get("added", [])), len(result.get("updated", []))

    def _request(
        self,
        method: str,
        path: str,
        password: str = "",
        body: dict[str, Any] | None = None,
    ) -> Any:
        headers = {"budget-encryption-password": password} if password else {}
        try:
            response = self.client.request(method, path, headers=headers, json=body)
            response.raise_for_status()
            return response.json()["data"]
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if (
                "password" in exc.response.text.lower()
                or "decrypt" in exc.response.text.lower()
            ):
                detail = "Actual could not unlock this budget. Check its encryption password."
            else:
                detail = (
                    f"Actual returned HTTP {status}. Check the budget and try again."
                )
            raise UpstreamError(detail, "actual") from exc
        except (httpx.RequestError, ValueError, KeyError) as exc:
            raise UpstreamError(
                "Actual could not complete the request. Try again.", "actual"
            ) from exc
