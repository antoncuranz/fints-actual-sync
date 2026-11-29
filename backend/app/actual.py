from typing import Any
from urllib.parse import quote

import httpx

from app.contracts import Transaction, UpstreamError


class Actual:
    def __init__(self, client: httpx.Client):
        self.client = client

    def budgets(self) -> dict[str, str]:
        return {
            budget["groupId"]: budget["name"]
            for budget in self._request("GET", "budgets")
        }

    def accounts(self, budget: str, password: str) -> dict[str, str]:
        return {
            account["id"]: account["name"]
            for account in self._request(
                "GET", f"budgets/{quote(budget, safe='')}/accounts", password
            )
        }

    def import_transactions(
        self, budget: str, account: str, transactions: list[Transaction], password: str
    ) -> tuple[int, int]:
        if not transactions:
            return 0, 0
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
