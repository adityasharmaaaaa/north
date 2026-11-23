"""Credentials at rest: Fernet (AES-128-CBC + HMAC) with ENCRYPTION_KEY. Also signs the
OAuth `state` (an encrypted, time-limited token) so the callback knows who started it."""

import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings
from app.core.errors import ServiceUnavailable, Unprocessable


def _fernet() -> Fernet:
    key = get_settings().encryption_key
    if key is None or not key.get_secret_value():
        raise ServiceUnavailable(
            "Integrations need ENCRYPTION_KEY in backend/.env (make encryption-key).",
            code="encryption_not_configured",
        )
    return Fernet(key.get_secret_value().encode())


def configured() -> bool:
    key = get_settings().encryption_key
    return bool(key and key.get_secret_value())


def seal(data: dict[str, Any]) -> str:
    return _fernet().encrypt(json.dumps(data).encode()).decode()


def unseal(token: str, max_age: int | None = None) -> dict[str, Any]:
    try:
        return json.loads(_fernet().decrypt(token.encode(), ttl=max_age))  # type: ignore[no-any-return]
    except InvalidToken as exc:
        raise Unprocessable(
            "That link has expired or was tampered with.", code="invalid_state"
        ) from exc


def new_key() -> str:
    return Fernet.generate_key().decode()
