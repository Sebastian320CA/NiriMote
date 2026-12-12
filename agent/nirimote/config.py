"""Configuration and paired-device storage.

Everything lives in a single JSON file (``~/.config/nirimote/config.json`` by
default). Paired device tokens are stored as SHA-256 hashes only.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_PORT = 8765

DEFAULT_SHORTCUTS: list[dict[str, str]] = [
    {
        "id": "screenshot",
        "label": "Screenshot",
        "icon": "camera",
        "command": "niri msg action screenshot",
    },
    {
        "id": "overview",
        "label": "Overview",
        "icon": "grid",
        "command": "niri msg action toggle-overview",
    },
    {
        "id": "browser",
        "label": "Browser",
        "icon": "globe",
        "command": "xdg-open https://duckduckgo.com",
    },
    {
        "id": "files",
        "label": "Files",
        "icon": "folder",
        "command": "xdg-open ~",
    },
]

DEFAULTS: dict[str, Any] = {
    "port": DEFAULT_PORT,
    "device_name": "",
    "devices": [],
    "shortcuts": DEFAULT_SHORTCUTS,
    "power": {
        "enabled": True,
        "lock": "loginctl lock-session",
        "suspend": "systemctl suspend",
        "reboot": "systemctl reboot",
        "poweroff": "systemctl poweroff",
        "logout": "niri msg action quit --skip-confirmation",
    },
}


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "nirimote"


def config_path() -> Path:
    override = os.environ.get("NIRIMOTE_CONFIG")
    return Path(override) if override else config_dir() / "config.json"


class Config:
    """Small JSON-backed configuration store."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or config_path()
        self.data: dict[str, Any] = json.loads(json.dumps(DEFAULTS))
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            self.save()
            return
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            # Keep defaults but do not overwrite a file the user may be fixing.
            return
        if isinstance(loaded, dict):
            for key, value in loaded.items():
                if key == "power" and isinstance(value, dict):
                    self.data["power"].update(value)
                else:
                    self.data[key] = value

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".config-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self.data, handle, indent=2)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def __getitem__(self, key: str) -> Any:
        return self.data[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)
