"""Pairing and token authentication.

Flow:
1. The agent shows a short-lived 6-digit pairing code on the PC.
2. The phone sends the code to ``POST /api/pair`` and receives a long random token.
3. Every later request or WebSocket session must present that token.

Only the SHA-256 hash of a token is stored on disk.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
import uuid
from dataclasses import dataclass

from .config import Config

CODE_TTL_SECONDS = 300
MAX_CODE_ATTEMPTS = 5


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass
class PairingCode:
    value: str
    expires_at: float
    attempts: int = 0


class Auth:
    def __init__(self, config: Config) -> None:
        self.config = config
        self._code = self._new_code()

    # -- pairing code -----------------------------------------------------

    @staticmethod
    def _new_code() -> PairingCode:
        value = f"{secrets.randbelow(1_000_000):06d}"
        return PairingCode(value=value, expires_at=time.time() + CODE_TTL_SECONDS)

    def current_code(self) -> PairingCode:
        if time.time() >= self._code.expires_at or self._code.attempts >= MAX_CODE_ATTEMPTS:
            self._code = self._new_code()
        return self._code

    def pair(self, code: str, name: str) -> dict[str, str] | None:
        """Exchange a pairing code for a device token. Returns None on failure."""
        current = self.current_code()
        current.attempts += 1
        if not hmac.compare_digest(current.value.encode(), str(code).strip().encode()):
            return None
        token = secrets.token_urlsafe(32)
        device = {
            "id": uuid.uuid4().hex[:8],
            "name": (name or "Phone").strip()[:40] or "Phone",
            "hash": _hash(token),
            "created": int(time.time()),
        }
        self.config.data["devices"].append(device)
        self.config.save()
        self._code = self._new_code()  # codes are single use
        return {"token": token, "device_id": device["id"]}

    # -- tokens -----------------------------------------------------------

    def verify(self, token: str | None) -> dict | None:
        if not token:
            return None
        digest = _hash(token)
        for device in self.config.data["devices"]:
            if hmac.compare_digest(device["hash"], digest):
                return device
        return None

    def devices(self) -> list[dict]:
        return [
            {"id": d["id"], "name": d["name"], "created": d["created"]}
            for d in self.config.data["devices"]
        ]

    def revoke(self, device_id: str) -> bool:
        before = len(self.config.data["devices"])
        self.config.data["devices"] = [
            d for d in self.config.data["devices"] if d["id"] != device_id
        ]
        changed = len(self.config.data["devices"]) != before
        if changed:
            self.config.save()
        return changed
