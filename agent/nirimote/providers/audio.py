"""Volume and microphone control through WirePlumber (``wpctl``)."""

from __future__ import annotations

import json
import re
import time

from ._exec import have, run

SINK = "@DEFAULT_AUDIO_SINK@"
SOURCE = "@DEFAULT_AUDIO_SOURCE@"
_VOLUME_RE = re.compile(r"Volume:\s*([0-9.]+)(\s*\[MUTED\])?")


class AudioProvider:
    available = have("wpctl")
    apps_available = have("pactl")

    def __init__(self) -> None:
        self._apps: list[dict] = []
        self._apps_t = 0.0

    async def apps(self) -> list[dict]:
        """Playback streams per application (needs pactl from pipewire-pulse)."""
        if not self.apps_available:
            return []
        now = time.monotonic()
        if now - self._apps_t < 1.5:
            return self._apps
        self._apps_t = now
        code, out = await run("pactl", "-f", "json", "list", "sink-inputs", timeout=2.0)
        apps: list[dict] = []
        if code == 0 and out.strip():
            try:
                for item in json.loads(out):
                    channels = list((item.get("volume") or {}).values())
                    pct = int(str(channels[0]["value_percent"]).rstrip("%")) if channels else 0
                    props = item.get("properties") or {}
                    name = props.get("application.name") or props.get("media.name") or "Stream"
                    apps.append(
                        {"id": int(item["index"]), "name": str(name)[:40], "volume": round(pct / 100, 2),
                         "muted": bool(item.get("mute"))}
                    )
            except (ValueError, KeyError, TypeError, IndexError):
                apps = []
        self._apps = sorted(apps, key=lambda a: a["name"].lower())[:10]
        return self._apps

    async def set_app_volume(self, stream_id: int, value: float) -> None:
        pct = int(min(max(float(value), 0.0), 1.0) * 100)
        await run("pactl", "set-sink-input-volume", str(int(stream_id)), f"{pct}%", timeout=2.0)
        self._apps_t = 0.0

    async def toggle_app_mute(self, stream_id: int) -> None:
        await run("pactl", "set-sink-input-mute", str(int(stream_id)), "toggle", timeout=2.0)
        self._apps_t = 0.0

    async def _read(self, target: str) -> dict | None:
        code, out = await run("wpctl", "get-volume", target, timeout=1.5)
        match = _VOLUME_RE.search(out) if code == 0 else None
        if not match:
            return None
        return {"volume": round(float(match.group(1)), 3), "muted": bool(match.group(2))}

    async def snapshot(self) -> dict:
        if not self.available:
            return {"available": False}
        return {
            "available": True,
            "output": await self._read(SINK),
            "input": await self._read(SOURCE),
            "apps": await self.apps(),
        }

    async def set_volume(self, value: float, source: bool = False) -> None:
        value = min(max(float(value), 0.0), 1.0)
        await run("wpctl", "set-volume", SOURCE if source else SINK, f"{value:.3f}", timeout=2.0)

    async def toggle_mute(self, source: bool = False) -> None:
        await run("wpctl", "set-mute", SOURCE if source else SINK, "toggle", timeout=2.0)
