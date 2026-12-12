"""Pairing and token authentication.

Flow:
1. On the PC, ``nirimote code`` opens a short pairing window and shows a 6-digit code.
   (The very first run, with no paired phone yet, opens one automatically.)
2. The phone sends the code to ``POST /api/pair`` and receives a long random token.
3. Every later request or WebSocket session must present that token.

Hardening:
- Pairing is closed unless the owner opened it, and closes after 2 minutes, after
  one success, or after 5 wrong guesses.
- Wrong guesses also trigger a growing lockout (30 s, 60 s, ... up to 15 min), so a
  guesser on the network cannot keep retrying.
- Only the SHA-256 hash of a token is stored on disk.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import time
import uuid
from dataclasses import dataclass

from .config import Config

audit = logging.getLogger("nirimote.audit")

PAIR_WINDOW_SECONDS = 120
MAX_ATTEMPTS_PER_WINDOW = 5
LOCKOUT_BASE_SECONDS = 30
LOCKOUT_MAX_SECONDS = 900
LAST_SEEN_SAVE_INTERVAL = 120


class PairError(Exception):
    """Raised when pairing cannot proceed. ``kind`` is closed, locked or invalid."""

    def __init__(self, kind: str, retry_after: int = 0) -> None:
        super().__init__(kind)
        self.kind = kind
        self.retry_after = retry_after


@dataclass
class PairingWindow:
    code: str
    expires_at: float
    attempts: int = 0


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Auth:
    def __init__(self, config: Config) -> None:
        self.config = config
        self._window: PairingWindow | None = None
        self._strikes = 0
        self._locked_until = 0.0
        self._last_save = 0.0
        self._dirty = False

    # -- pairing window ---------------------------------------------------

    def _expire(self) -> None:
        if self._window and time.time() >= self._window.expires_at:
            audit.info("pairing window expired")
            self._window = None

    def locked_for(self) -> int:
        return max(0, int(self._locked_until - time.time() + 0.999))

    def open_pairing(self) -> PairingWindow:
        """Open (or refresh) the pairing window. Raises PairError if locked out."""
        remaining = self.locked_for()
        if remaining:
            raise PairError("locked", remaining)
        self._window = PairingWindow(
            code=f"{secrets.randbelow(1_000_000):06d}",
            expires_at=time.time() + PAIR_WINDOW_SECONDS,
        )
        audit.info("pairing window opened (%ss)", PAIR_WINDOW_SECONDS)
        return self._window

    def close_pairing(self) -> None:
        self._window = None

    def current_window(self) -> PairingWindow | None:
        self._expire()
        return self._window

    # -- pairing ----------------------------------------------------------

    def pair(self, code: str, name: str, client_ip: str = "?") -> dict[str, str]:
        remaining = self.locked_for()
        if remaining:
            audit.warning("pairing refused from %s: locked for %ss", client_ip, remaining)
            raise PairError("locked", remaining)
        window = self.current_window()
        if window is None:
            audit.warning("pairing refused from %s: window closed", client_ip)
            raise PairError("closed")

        window.attempts += 1
        if not hmac.compare_digest(window.code.encode(), str(code).strip().encode()):
            audit.warning("wrong pairing code from %s (%d/%d)", client_ip, window.attempts, MAX_ATTEMPTS_PER_WINDOW)
            if window.attempts >= MAX_ATTEMPTS_PER_WINDOW:
                self._window = None
                lock = min(LOCKOUT_BASE_SECONDS * (2**self._strikes), LOCKOUT_MAX_SECONDS)
                self._strikes += 1
                self._locked_until = time.time() + lock
                audit.warning("too many wrong codes: pairing locked for %ss", lock)
                raise PairError("locked", lock)
            raise PairError("invalid")

        token = secrets.token_urlsafe(32)
        device = {
            "id": uuid.uuid4().hex[:8],
            "name": (name or "Phone").strip()[:40] or "Phone",
            "hash": _hash(token),
            "created": int(time.time()),
            "last_seen": int(time.time()),
        }
        self.config.data["devices"].append(device)
        self.config.save()
        self._window = None  # codes are single use
        self._strikes = 0
        audit.info("paired device %s (%s) from %s", device["id"], device["name"], client_ip)
        return {"token": token, "device_id": device["id"]}

    # -- tokens -----------------------------------------------------------

    def verify(self, token: str | None) -> dict | None:
        if not token:
            return None
        digest = _hash(token)
        for device in self.config.data["devices"]:
            if hmac.compare_digest(device["hash"], digest):
                self._touch(device)
                return device
        return None

    def _touch(self, device: dict) -> None:
        now = int(time.time())
        device["last_seen"] = now
        self._dirty = True
        if now - self._last_save > LAST_SEEN_SAVE_INTERVAL:
            self.flush()

    def flush(self) -> None:
        if self._dirty:
            try:
                self.config.save()
                self._dirty = False
                self._last_save = time.time()
            except OSError:
                pass

    def devices(self) -> list[dict]:
        return [
            {
                "id": d["id"],
                "name": d["name"],
                "created": d["created"],
                "last_seen": d.get("last_seen", d["created"]),
            }
            for d in self.config.data["devices"]
        ]

    def revoke(self, device_id: str) -> bool:
        before = len(self.config.data["devices"])
        self.config.data["devices"] = [d for d in self.config.data["devices"] if d["id"] != device_id]
        changed = len(self.config.data["devices"]) != before
        if changed:
            self.config.save()
            audit.info("revoked device %s", device_id)
        return changed

    def revoke_all(self) -> int:
        count = len(self.config.data["devices"])
        self.config.data["devices"] = []
        self.config.save()
        audit.info("revoked all devices (%d)", count)
        return count
