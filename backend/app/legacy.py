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
    def budget_encryption_password(self) -> str: ...


def validate_legacy(
    settings: Settings,
    connections: Iterable[LegacyConnection],
    mappings: Iterable[LegacyMapping],
) -> str:
    owner = settings.migration_owner.strip()
    try:
        for connection in connections:
            if not owner:
                raise RuntimeError("Set MIGRATION_OWNER to the existing user's login.")
            if connection.blz != BANK_CODE or connection.url.rstrip("/") != BANK_URL:
                raise RuntimeError(
                    "An existing connection uses a different Consorsbank routing code or URL."
                )
            settings.cipher.decrypt(connection.pin.encode())
        for mapping in mappings:
            if mapping.budget_encryption_password:
                settings.cipher.decrypt(mapping.budget_encryption_password.encode())
    except InvalidToken as exc:
        raise RuntimeError(
            "The legacy credentials could not be decrypted with FERNET_KEY."
        ) from exc
    return owner
