"""Low-resolution screen preview through ``grim``."""

from __future__ import annotations

import asyncio
import time

from ._exec import have, run_bytes


class ScreenProvider:
    available = have("grim")
    mime = "image/jpeg"
    MIN_INTERVAL = 0.6

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._last = 0.0
        self._cache = b""

    async def capture(self) -> bytes:
        """JPEG of all outputs at reduced size. Throttled so a phone cannot flood the PC."""
        async with self._lock:
            if time.monotonic() - self._last < self.MIN_INTERVAL and self._cache:
                return self._cache
            code, data = await run_bytes("grim", "-t", "jpeg", "-q", "55", "-s", "0.35", "-", timeout=6.0)
            if code == 0 and data:
                self._cache, self._last = data, time.monotonic()
            return self._cache if code == 0 else b""
