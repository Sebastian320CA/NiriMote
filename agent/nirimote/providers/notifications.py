"""Mirror desktop notifications to the phone.

Works with any notification daemon (mako, dunst, swaync, ...) by watching the
session bus for ``org.freedesktop.Notifications.Notify`` calls through
``busctl --user monitor``. Nothing is read from disk and nothing is stored beyond
the last few entries in memory.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from typing import Awaitable, Callable

from ._exec import have, run

MATCH = "type='method_call',interface='org.freedesktop.Notifications',member='Notify'"
MAX_ITEMS = 30


def parse_notify(line: str) -> dict | None:
    """Parse one ``busctl --json=short`` line. Returns None if it is not a Notify call."""
    try:
        msg = json.loads(line)
    except json.JSONDecodeError:
        return None
    if msg.get("member") != "Notify":
        return None
    data = (msg.get("payload") or {}).get("data")
    if not isinstance(data, list) or len(data) < 5:
        return None
    app, _replaces, _icon, summary, body = data[:5]
    if not isinstance(summary, str) or not isinstance(app, str):
        return None
    return {
        "app": app[:60],
        "summary": summary[:200],
        "body": (body if isinstance(body, str) else "")[:500],
    }


class NotificationProvider:
    def __init__(self) -> None:
        self.available = have("busctl")
        self.items: deque[dict] = deque(maxlen=MAX_ITEMS)
        self._seq = 0
        self._task: asyncio.Task | None = None
        self.on_new: Callable[[dict], Awaitable[None]] | None = None

    def start(self) -> None:
        if self.available and self._task is None:
            self._task = asyncio.create_task(self._watch(), name="nirimote-notifications")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _watch(self) -> None:
        failures = 0
        while failures < 5:
            started = time.monotonic()
            try:
                proc = await asyncio.create_subprocess_exec(
                    "busctl", "--user", "--json=short", f"--match={MATCH}", "monitor",
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                    stdin=asyncio.subprocess.DEVNULL,
                )
            except OSError:
                self.available = False
                return
            assert proc.stdout is not None
            try:
                async for raw in proc.stdout:
                    item = parse_notify(raw.decode("utf-8", "replace"))
                    if item:
                        await self._add(item)
            finally:
                if proc.returncode is None:
                    proc.kill()
                await proc.wait()
            failures = failures + 1 if time.monotonic() - started < 10 else 0
            await asyncio.sleep(2)
        self.available = False

    async def _add(self, item: dict) -> None:
        self._seq += 1
        item = {**item, "id": self._seq, "ts": time.time()}
        self.items.appendleft(item)
        if self.on_new:
            await self.on_new(item)

    def snapshot(self) -> dict:
        return {"available": self.available, "items": list(self.items)[:20]}

    def clear(self) -> None:
        self.items.clear()

    async def dismiss_on_desktop(self) -> None:
        if have("makoctl"):
            await run("makoctl", "dismiss", "--all", timeout=2.0)
        elif have("dunstctl"):
            await run("dunstctl", "close-all", timeout=2.0)
        elif have("swaync-client"):
            await run("swaync-client", "--close-all", timeout=2.0)
