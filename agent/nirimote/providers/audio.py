"""Volume and microphone control through WirePlumber (``wpctl``)."""

from __future__ import annotations

import re

from ._exec import have, run

SINK = "@DEFAULT_AUDIO_SINK@"
SOURCE = "@DEFAULT_AUDIO_SOURCE@"
_VOLUME_RE = re.compile(r"Volume:\s*([0-9.]+)(\s*\[MUTED\])?")


class AudioProvider:
    available = have("wpctl")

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
        }

    async def set_volume(self, value: float, source: bool = False) -> None:
        value = min(max(float(value), 0.0), 1.0)
        await run("wpctl", "set-volume", SOURCE if source else SINK, f"{value:.3f}", timeout=2.0)

    async def toggle_mute(self, source: bool = False) -> None:
        await run("wpctl", "set-mute", SOURCE if source else SINK, "toggle", timeout=2.0)
