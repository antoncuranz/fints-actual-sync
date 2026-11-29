from collections.abc import Iterable
from typing import Protocol

from cryptography.fernet import InvalidToken

from app.config import Settings
from app.consorsbank import BANK_CODE, BANK_URL


class LegacyConnection(Protocol):
    @property
    def blz(self) -> str: ...
    @property
    def url(self) -> str: ...
    @property
    def pin(self) -> str: ...


class LegacyMapping(Protocol):
    @property
    def actual_budget_id(self) -> str: ...
    @property
    def budget_encryption_password(self) -> str: ...


def validate_legacy(
    settings: Settings,
    connections: Iterable[LegacyConnection],
    mappings: Iterable[LegacyMapping],
) -> str:
    owner = settings.migration_owner.strip()
    allowed = settings.user_budgets.get(owner)
    try:
        for connection in connections:
            if allowed is None:
                raise RuntimeError(
                    "Set MIGRATION_OWNER to the existing user's login in USER_BUDGETS."
                )
            if connection.blz != BANK_CODE or connection.url.rstrip("/") != BANK_URL:
                raise RuntimeError(
                    "An existing connection uses a different Consorsbank routing code or URL."
                )
            settings.cipher.decrypt(connection.pin.encode())
        for mapping in mappings:
            if allowed is None or mapping.actual_budget_id not in allowed:
                raise RuntimeError(
                    "Add all existing Actual budget IDs to the migration owner's USER_BUDGETS entry."
                )
            if mapping.budget_encryption_password:
                settings.cipher.decrypt(mapping.budget_encryption_password.encode())
    except InvalidToken as exc:
        raise RuntimeError(
            "The legacy credentials could not be decrypted with FERNET_KEY."
        ) from exc
    return owner
