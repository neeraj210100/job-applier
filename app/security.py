"""Encryption-at-rest for platform credentials (Fernet / AES-128-CBC + HMAC)."""

from __future__ import annotations

import json
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from .config import Settings


class VaultError(RuntimeError):
    pass


class Vault:
    """Encrypts small JSON secret bundles.

    Key resolution: ``APPLYPILOT_VAULT_KEY`` if set, otherwise a key file under the
    data directory that is generated on first use. Secrets never leave the process
    in plaintext: API responses only report which secret fields are present.
    """

    def __init__(self, settings: Settings) -> None:
        self._fernet = Fernet(self._load_key(settings))

    @staticmethod
    def _load_key(settings: Settings) -> bytes:
        if settings.vault_key:
            key = settings.vault_key.encode("utf-8")
            try:
                Fernet(key)
            except Exception as exc:  # noqa: BLE001
                raise VaultError("APPLYPILOT_VAULT_KEY is not a valid Fernet key") from exc
            return key
        path: Path = settings.vault_key_path
        if path.exists():
            key = path.read_bytes().strip()
            try:
                Fernet(key)
            except Exception as exc:  # noqa: BLE001
                raise VaultError(f"Vault key file {path} is corrupt") from exc
            return key
        key = Fernet.generate_key()
        path.write_bytes(key)
        try:
            path.chmod(0o600)
        except OSError:
            pass
        return key

    def encrypt(self, secrets: dict) -> str:
        payload = json.dumps(secrets, ensure_ascii=False).encode("utf-8")
        return self._fernet.encrypt(payload).decode("ascii")

    def decrypt(self, token: str | None) -> dict:
        if not token:
            return {}
        try:
            raw = self._fernet.decrypt(token.encode("ascii"))
        except InvalidToken as exc:
            raise VaultError("Stored credentials could not be decrypted with the current vault key") from exc
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, dict) else {}
