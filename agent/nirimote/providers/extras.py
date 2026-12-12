"""Shortcuts, power actions, brightness and clipboard."""

from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import urlparse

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

    def save(self, shortcut_id: str, label: str, icon: str, command: str) -> str:
        """Create or replace a shortcut. Returns an error text or ''."""
        if not re.fullmatch(r"[a-z0-9_-]{1,32}", shortcut_id):
            return "invalid id"
        label = label.strip()[:24]
        command = command.strip()[:500]
        if not label or not command:
            return "label and command are required"
        entry = {"id": shortcut_id, "label": label, "icon": icon if re.fullmatch(r"[a-z-]{1,16}", icon) else "bolt", "command": command}
        items = [s for s in self.config.get("shortcuts", []) if s.get("id") != shortcut_id]
        if len(items) >= 24:
            return "too many shortcuts"
        items.append(entry)
        self.config.data["shortcuts"] = items
        self.config.save()
        return ""

    def delete(self, shortcut_id: str) -> bool:
        before = self.config.get("shortcuts", [])
        after = [s for s in before if s.get("id") != shortcut_id]
        if len(after) == len(before):
            return False
        self.config.data["shortcuts"] = after
        self.config.save()
        return True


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


async def open_link(url: str) -> str:
    """Open an http(s) link in the PC's default browser. Returns an error text or ''."""
    url = url.strip()
    parsed = urlparse(url)
    if len(url) > 2000 or parsed.scheme not in ("http", "https") or not parsed.netloc:
        return "only http and https links are allowed"
    code, _ = await run("xdg-open", url, timeout=3.0, capture=False)
    return "" if code in (0, 124) else "could not open the link"


def safe_filename(name: str) -> str:
    """Reduce an uploaded file name to a harmless single path component."""
    name = os.path.basename(name.replace("\\", "/"))
    name = re.sub(r"[\x00-\x1f<>:\"|?*]", "_", name).strip(" .")
    return (name or "file")[:120]


def unique_path(directory: Path, name: str) -> Path:
    target = directory / name
    stem, suffix = target.stem, target.suffix
    n = 1
    while target.exists():
        target = directory / f"{stem}-{n}{suffix}"
        n += 1
    return target
