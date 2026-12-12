"""State aggregation, history and action dispatch."""

from __future__ import annotations

import asyncio
import logging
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
    open_link,
)
from .providers.input import InputProvider
from .providers.media import MediaProvider
from .providers.niri import NiriProvider
from .providers.notifications import NotificationProvider
from .providers.screen import ScreenProvider
from .providers.system import SystemProvider, end_process

audit = logging.getLogger("nirimote.audit")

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
            self.input = demo.DemoInput()
            self.notes = demo.DemoNotifications()
            self.screen = demo.DemoScreen()
        else:
            self.system = SystemProvider()
            self.audio = AudioProvider()
            self.media = MediaProvider()
            self.niri = NiriProvider()
            self.brightness = BrightnessProvider()
            self.clipboard = ClipboardProvider()
            self.input = InputProvider()
            self.notes = NotificationProvider()
            self.screen = ScreenProvider()
        self.tls = False
        self.notes.on_new = self._on_note
        self.shortcuts = ShortcutProvider(config)
        self.power = PowerProvider(config)

        self.clients: set[Any] = set()
        self.history: deque[dict] = deque(maxlen=HISTORY_LENGTH)
        self.latest: dict = {}
        self._wake = asyncio.Event()
        self._task: asyncio.Task | None = None

        # Action name -> permission it requires (see config "permissions").
        self._needs: dict[str, str] = {
            "input.move": "input", "input.scroll": "input", "input.click": "input", "input.button": "input",
            "input.key": "input", "input.text": "input",
            "clipboard.read": "clipboard_read", "clipboard.write": "clipboard_write",
            "notify.clear": "notifications", "process.end": "kill_process", "link.open": "open_links",
            "shortcut.save": "edit_shortcuts", "shortcut.delete": "edit_shortcuts",
        }
        # High-rate actions that must not trigger a full state refresh.
        self._quiet = {"input.move", "input.scroll", "input.click", "input.button", "input.key", "input.text"}
        # Actions worth recording in the audit log.
        self._audited = {
            "shortcut.run", "power.run", "process.end", "link.open", "shortcut.save", "shortcut.delete",
            "niri.close_window", "clipboard.write", "clipboard.read",
        }

        self._actions: dict[str, Callable[[dict], Awaitable[dict | None]]] = {
            "input.move": self._a_move,
            "input.scroll": self._a_wheel,
            "input.click": self._a_click,
            "input.button": self._a_button,
            "input.key": self._a_key,
            "input.text": self._a_text,
            "notify.clear": self._a_notify_clear,
            "audio.app_volume": self._a_app_volume,
            "audio.app_mute": self._a_app_mute,
            "process.end": self._a_end_process,
            "niri.move_window": self._a_move_window,
            "link.open": self._a_link,
            "shortcut.save": self._a_shortcut_save,
            "shortcut.delete": self._a_shortcut_delete,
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
        if self.config.allowed("notifications"):
            self.notes.start()

    async def _on_note(self, item: dict) -> None:
        if self.config.allowed("notifications"):
            await self.broadcast({"t": "notify", "item": item})

    async def stop(self) -> None:
        await self.notes.stop()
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
            "tls": self.tls,
            "permissions": dict(self.config.get("permissions", {})),
            "input": self.input.info(),
            "shortcuts": self.shortcuts.listing(),
            "power": self.power.info(),
            "clipboard": bool(self.clipboard.available),
            "screen": bool(self.screen.available) and self.config.allowed("screen_preview"),
            "upload": self.config.allowed("upload"),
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
            "notifications": self.notes.snapshot() if self.config.allowed("notifications") else {"available": False},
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

    async def dispatch(self, name: str, args: dict | None, device: str = "?") -> dict:
        handler = self._actions.get(name)
        if handler is None:
            return {"ok": False, "error": "unknown action"}
        needed = self._needs.get(name)
        if needed and not self.config.allowed(needed):
            audit.warning("blocked %s from %s: permission '%s' is off", name, device, needed)
            return {"ok": False, "error": f"'{needed}' is disabled on this PC"}
        try:
            result = await handler(args or {})
        except ActionError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception:  # noqa: BLE001 - a failing action must never drop the connection
            logging.getLogger("nirimote").exception("action %s failed", name)
            return {"ok": False, "error": "internal error"}
        if name in self._audited:
            audit.info("%s by %s", name, device)
        if name not in self._quiet:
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

    # -- input ------------------------------------------------------------

    async def _a_move(self, a: dict) -> None:
        self.input.move(_num(a, "dx", -400, 400), _num(a, "dy", -400, 400))

    async def _a_wheel(self, a: dict) -> None:
        self.input.scroll(_num(a, "amount", -20, 20))

    async def _a_click(self, a: dict) -> None:
        button = str(a.get("button", "left"))
        if button not in ("left", "right", "middle"):
            raise ActionError("invalid button")
        await self.input.click(button, int(_num(a, "count", 1, 3)) if "count" in a else 1)

    async def _a_button(self, a: dict) -> None:
        button = str(a.get("button", "left"))
        if button not in ("left", "right", "middle"):
            raise ActionError("invalid button")
        await self.input.button(button, bool(a.get("down")))

    async def _a_key(self, a: dict) -> None:
        mods = a.get("mods") or []
        if not isinstance(mods, list) or len(mods) > 4:
            raise ActionError("invalid modifiers")
        if not await self.input.key(str(a.get("name", "")), [str(m) for m in mods]):
            raise ActionError("key not available (is ydotool installed?)")

    async def _a_text(self, a: dict) -> None:
        text = a.get("text")
        if not isinstance(text, str) or not text:
            raise ActionError("'text' must be a non-empty string")
        if not await self.input.text(text):
            raise ActionError("typing not available (install wtype or ydotool)")

    # -- other new actions ------------------------------------------------

    async def _a_notify_clear(self, a: dict) -> None:
        self.notes.clear()
        if a.get("desktop"):
            await self.notes.dismiss_on_desktop()

    async def _a_app_volume(self, a: dict) -> None:
        await self.audio.set_app_volume(_int(a, "id"), _num(a, "value", 0.0, 1.0))

    async def _a_app_mute(self, a: dict) -> None:
        await self.audio.toggle_app_mute(_int(a, "id"))

    async def _a_end_process(self, a: dict) -> None:
        if self.demo:
            return
        error = end_process(_int(a, "pid"))
        if error:
            raise ActionError(error)

    async def _a_move_window(self, a: dict) -> None:
        await self.niri.move_window(_int(a, "id"), _int(a, "idx"))

    async def _a_link(self, a: dict) -> None:
        url = a.get("url")
        if not isinstance(url, str):
            raise ActionError("'url' must be a string")
        if self.demo:
            if not url.startswith(("http://", "https://")):
                raise ActionError("only http and https links are allowed")
            return
        error = await open_link(url)
        if error:
            raise ActionError(error)

    async def _a_shortcut_save(self, a: dict) -> None:
        error = self.shortcuts.save(
            str(a.get("id", "")), str(a.get("label", "")), str(a.get("icon", "bolt")), str(a.get("command", ""))
        )
        if error:
            raise ActionError(error)
        await self.broadcast({"t": "shortcuts", "shortcuts": self.shortcuts.listing()})

    async def _a_shortcut_delete(self, a: dict) -> None:
        if not self.shortcuts.delete(str(a.get("id", ""))):
            raise ActionError("unknown shortcut")
        await self.broadcast({"t": "shortcuts", "shortcuts": self.shortcuts.listing()})
