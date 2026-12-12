"""State aggregation, history and action dispatch."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from typing import Any, Awaitable, Callable

from . import __version__
from .config import Config
from .providers import demo
from .providers.audio import AudioProvider
from .providers.extras import (
    BrightnessProvider,
    ClipboardProvider,
    PowerProvider,
    ShortcutProvider,
)
from .providers.media import MediaProvider
from .providers.niri import NiriProvider
from .providers.system import SystemProvider

HISTORY_LENGTH = 90
PROVIDER_TIMEOUT = 2.5


class ActionError(Exception):
    """Raised for invalid action arguments."""


def _num(args: dict, key: str, lo: float, hi: float) -> float:
    try:
        value = float(args[key])
    except (KeyError, TypeError, ValueError) as exc:
        raise ActionError(f"'{key}' must be a number") from exc
    if value != value:  # NaN
        raise ActionError(f"'{key}' must be a number")
    return min(max(value, lo), hi)


def _int(args: dict, key: str) -> int:
    try:
        value = int(args[key])
    except (KeyError, TypeError, ValueError) as exc:
        raise ActionError(f"'{key}' must be an integer") from exc
    if not 0 <= value < 2**53:
        raise ActionError(f"'{key}' is out of range")
    return value


class Hub:
    def __init__(self, config: Config, demo_mode: bool = False) -> None:
        self.config = config
        self.demo = demo_mode
        if demo_mode:
            self.system = demo.DemoSystem()
            self.audio = demo.DemoAudio()
            self.media = demo.DemoMedia()
            self.niri = demo.DemoNiri()
            self.brightness = demo.DemoBrightness()
            self.clipboard = demo.DemoClipboard()
        else:
            self.system = SystemProvider()
            self.audio = AudioProvider()
            self.media = MediaProvider()
            self.niri = NiriProvider()
            self.brightness = BrightnessProvider()
            self.clipboard = ClipboardProvider()
        self.shortcuts = ShortcutProvider(config)
        self.power = PowerProvider(config)

        self.clients: set[Any] = set()
        self.history: deque[dict] = deque(maxlen=HISTORY_LENGTH)
        self.latest: dict = {}
        self._wake = asyncio.Event()
        self._task: asyncio.Task | None = None

        self._actions: dict[str, Callable[[dict], Awaitable[dict | None]]] = {
            "audio.volume": self._a_volume,
            "audio.mute": self._a_mute,
            "media.command": self._a_media,
            "media.seek": self._a_seek,
            "niri.focus_workspace": self._a_focus_ws,
            "niri.focus_window": self._a_focus_win,
            "niri.close_window": self._a_close_win,
            "niri.action": self._a_niri_action,
            "shortcut.run": self._a_shortcut,
            "power.run": self._a_power,
            "brightness.set": self._a_brightness,
            "clipboard.read": self._a_clip_read,
            "clipboard.write": self._a_clip_write,
        }

    # -- lifecycle --------------------------------------------------------

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="nirimote-hub")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    # -- state ------------------------------------------------------------

    def hello(self) -> dict:
        return {
            "t": "hello",
            "version": __version__,
            "demo": self.demo,
            "host": getattr(self.system, "hostname", ""),
            "shortcuts": self.shortcuts.listing(),
            "power": self.power.info(),
            "clipboard": bool(self.clipboard.available),
            "history": list(self.history),
        }

    async def _safe(self, coro: Awaitable[dict]) -> dict:
        try:
            return await asyncio.wait_for(coro, timeout=PROVIDER_TIMEOUT)
        except Exception:  # noqa: BLE001 - one broken provider must not stop the others
            return {"available": False}

    async def collect(self) -> dict:
        system, audio, media, niri, brightness = await asyncio.gather(
            self._safe(self.system.snapshot()),
            self._safe(self.audio.snapshot()),
            self._safe(self.media.snapshot()),
            self._safe(self.niri.snapshot()),
            self._safe(self.brightness.snapshot()),
        )
        state = {
            "t": "state",
            "ts": time.time(),
            "system": system,
            "audio": audio,
            "media": media,
            "niri": niri,
            "brightness": brightness,
        }
        if "cpu" in system:
            self.history.append(
                {
                    "cpu": system["cpu"]["percent"],
                    "mem": system["memory"]["percent"],
                    "down": system["net"]["down"],
                    "up": system["net"]["up"],
                }
            )
        self.latest = state
        return state

    async def _loop(self) -> None:
        while True:
            if not self.clients:
                self._wake.clear()
                try:
                    await asyncio.wait_for(self._wake.wait(), timeout=1.0)
                except asyncio.TimeoutError:
                    pass
                if not self.clients:
                    continue
            state = await self.collect()
            await self.broadcast(state)
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=1.0)
            except asyncio.TimeoutError:
                pass

    async def broadcast(self, message: dict) -> None:
        for client in list(self.clients):
            try:
                await client.send_json(message)
            except Exception:  # noqa: BLE001
                self.clients.discard(client)

    def refresh_soon(self) -> None:
        self._wake.set()

    # -- actions ----------------------------------------------------------

    async def dispatch(self, name: str, args: dict | None) -> dict:
        handler = self._actions.get(name)
        if handler is None:
            return {"ok": False, "error": "unknown action"}
        try:
            result = await handler(args or {})
        except ActionError as exc:
            return {"ok": False, "error": str(exc)}
        self.refresh_soon()
        return {"ok": True, **(result or {})}

    async def _a_volume(self, a: dict) -> None:
        await self.audio.set_volume(_num(a, "value", 0.0, 1.0), source=bool(a.get("input")))

    async def _a_mute(self, a: dict) -> None:
        await self.audio.toggle_mute(source=bool(a.get("input")))

    async def _a_media(self, a: dict) -> None:
        name = str(a.get("name", ""))
        if name not in ("play_pause", "next", "previous"):
            raise ActionError("invalid media command")
        await self.media.command(name)

    async def _a_seek(self, a: dict) -> None:
        await self.media.seek(_num(a, "seconds", 0.0, 86400.0))

    async def _a_focus_ws(self, a: dict) -> None:
        await self.niri.focus_workspace(_int(a, "idx"))

    async def _a_focus_win(self, a: dict) -> None:
        await self.niri.focus_window(_int(a, "id"))

    async def _a_close_win(self, a: dict) -> None:
        await self.niri.close_window(_int(a, "id"))

    async def _a_niri_action(self, a: dict) -> None:
        if not await self.niri.simple(str(a.get("name", ""))):
            raise ActionError("action not allowed")

    async def _a_shortcut(self, a: dict) -> None:
        if not await self.shortcuts.run(str(a.get("id", ""))):
            raise ActionError("unknown shortcut")

    async def _a_power(self, a: dict) -> None:
        result = await self.power.run(str(a.get("name", "")), bool(a.get("confirm")))
        if result != "ok":
            raise ActionError(result)

    async def _a_brightness(self, a: dict) -> None:
        await self.brightness.set(_num(a, "percent", 1, 100))

    async def _a_clip_read(self, a: dict) -> dict:
        text = await self.clipboard.read()
        if text is None:
            raise ActionError("clipboard unavailable")
        return {"text": text}

    async def _a_clip_write(self, a: dict) -> None:
        text = a.get("text")
        if not isinstance(text, str):
            raise ActionError("'text' must be a string")
        if not await self.clipboard.write(text):
            raise ActionError("clipboard unavailable")
