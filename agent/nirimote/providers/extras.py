"""Shortcuts, power actions, brightness and clipboard."""

from __future__ import annotations

from ..config import Config
from ._exec import have, run, run_shell

MAX_CLIPBOARD_BYTES = 64 * 1024
POWER_ACTIONS = ("lock", "suspend", "reboot", "poweroff", "logout")
# Actions that end the session or the machine must be confirmed explicitly.
POWER_NEEDS_CONFIRM = {"suspend", "reboot", "poweroff", "logout"}


class ShortcutProvider:
    """Runs user-defined commands by id. Commands never leave the PC."""

    def __init__(self, config: Config) -> None:
        self.config = config

    def listing(self) -> list[dict]:
        return [
            {"id": s["id"], "label": s.get("label", s["id"]), "icon": s.get("icon", "bolt")}
            for s in self.config.get("shortcuts", [])
            if isinstance(s, dict) and "id" in s and "command" in s
        ]

    async def run(self, shortcut_id: str) -> bool:
        for shortcut in self.config.get("shortcuts", []):
            if isinstance(shortcut, dict) and shortcut.get("id") == shortcut_id:
                await run_shell(str(shortcut["command"]))
                return True
        return False


class PowerProvider:
    def __init__(self, config: Config) -> None:
        self.config = config

    def info(self) -> dict:
        power = self.config.get("power", {})
        return {
            "enabled": bool(power.get("enabled", True)),
            "actions": [a for a in POWER_ACTIONS if power.get(a)],
        }

    async def run(self, name: str, confirm: bool) -> str:
        power = self.config.get("power", {})
        if not power.get("enabled", True):
            return "disabled"
        if name not in POWER_ACTIONS or not power.get(name):
            return "unknown"
        if name in POWER_NEEDS_CONFIRM and not confirm:
            return "confirm_required"
        await run_shell(str(power[name]))
        return "ok"


class BrightnessProvider:
    available = have("brightnessctl")

    async def snapshot(self) -> dict:
        if not self.available:
            return {"available": False}
        code, out = await run("brightnessctl", "-m", timeout=1.5)
        if code != 0 or not out.strip():
            return {"available": False}
        parts = out.strip().splitlines()[0].split(",")
        try:
            return {"available": True, "percent": int(parts[3].rstrip("%"))}
        except (IndexError, ValueError):
            return {"available": False}

    async def set(self, percent: float) -> None:
        percent = int(min(max(float(percent), 1), 100))
        await run("brightnessctl", "set", f"{percent}%", timeout=2.0)


class ClipboardProvider:
    available = have("wl-copy") and have("wl-paste")

    async def read(self) -> str | None:
        if not self.available:
            return None
        code, out = await run("wl-paste", "--no-newline", timeout=2.0)
        return out[:MAX_CLIPBOARD_BYTES] if code == 0 else ""

    async def write(self, text: str) -> bool:
        if not self.available:
            return False
        data = text.encode("utf-8")[:MAX_CLIPBOARD_BYTES]
        code, _ = await run("wl-copy", timeout=2.0, stdin=data, capture=False)
        return code == 0
