"""Now-playing information and transport controls through ``playerctl``."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import unquote, urlparse

from ._exec import have, run

_FORMAT = (
    "{{status}}\t{{playerName}}\t{{artist}}\t{{title}}\t{{album}}"
    "\t{{mpris:artUrl}}\t{{mpris:length}}\t{{position}}"
)
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
_MAX_ART_BYTES = 5 * 1024 * 1024


class MediaProvider:
    available = have("playerctl")

    def __init__(self) -> None:
        self._art_file: Path | None = None

    async def snapshot(self) -> dict:
        if not self.available:
            return {"available": False}
        code, out = await run("playerctl", "metadata", "--format", _FORMAT, timeout=1.5)
        fields = out.rstrip("\n").split("\t") if code == 0 else []
        if len(fields) < 8 or not fields[0]:
            self._art_file = None
            return {"available": True, "active": False}

        status, player, artist, title, album, art_url, length, position = fields[:8]
        art = self._resolve_art(art_url)
        return {
            "available": True,
            "active": True,
            "status": status.lower(),
            "player": player,
            "artist": artist,
            "title": title,
            "album": album,
            "art": art,
            "length": _to_seconds(length),
            "position": _to_seconds(position),
        }

    def _resolve_art(self, art_url: str) -> str | None:
        self._art_file = None
        if not art_url:
            return None
        parsed = urlparse(art_url)
        if parsed.scheme in ("http", "https"):
            return art_url
        if parsed.scheme == "file":
            path = Path(unquote(parsed.path))
            try:
                if path.suffix.lower() in _IMAGE_SUFFIXES and path.stat().st_size <= _MAX_ART_BYTES:
                    self._art_file = path
                    return f"/api/media/art?v={int(path.stat().st_mtime)}"
            except OSError:
                return None
        return None

    @property
    def art_file(self) -> Path | None:
        """The one cover-art file currently reported by the player, if any."""
        return self._art_file

    async def command(self, name: str) -> None:
        mapping = {"play_pause": "play-pause", "next": "next", "previous": "previous"}
        if name in mapping:
            await run("playerctl", mapping[name], timeout=2.0)

    async def seek(self, seconds: float) -> None:
        await run("playerctl", "position", f"{max(float(seconds), 0.0):.2f}", timeout=2.0)


def _to_seconds(micro: str) -> float:
    try:
        return round(int(micro) / 1_000_000, 2)
    except ValueError:
        return 0.0
