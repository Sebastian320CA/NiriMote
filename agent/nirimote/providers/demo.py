"""Simulated providers for ``nirimote serve --demo``.

All values produced here are SIMULATED DATA. The state payload carries
``demo: true`` and the UI shows a visible "Demo data" badge.
"""

from __future__ import annotations

import math
import time
from pathlib import Path

GB = 1024**3

_TRACKS = [
    ("Midnight City", "M83", "Hurry Up, We're Dreaming", 243),
    ("Nightcall", "Kavinsky", "OutRun", 258),
    ("Resonance", "HOME", "Odyssey", 212),
]

_WINDOWS = [
    (1, "foot", "~/projects/NiriMote: nvim", 1),
    (2, "firefox", "NiriMote - Arch Wiki", 1),
    (3, "foot", "btop", 2),
    (4, "discord", "#general - Arch Linux", 2),
    (5, "spotify", "Spotify Premium", 3),
    (6, "org.gnome.Nautilus", "Downloads", 3),
]


class DemoSystem:
    hostname = "arch-niri"
    os_name = "Arch Linux (demo)"
    cpu_model = "Simulated 8-core CPU"

    def __init__(self) -> None:
        self._t0 = time.time()

    async def snapshot(self) -> dict:
        t = time.time() - self._t0
        cpu = 28 + 22 * math.sin(t / 3.1) + 9 * math.sin(t / 0.9)
        cores = [max(2.0, min(98.0, cpu + 18 * math.sin(t / 1.7 + i))) for i in range(8)]
        down = max(0.0, 1.6e6 + 1.4e6 * math.sin(t / 4.0) + 6e5 * math.sin(t * 1.3))
        up = max(0.0, 2.2e5 + 1.8e5 * math.sin(t / 2.5 + 1))
        mem_pct = 46 + 6 * math.sin(t / 11)
        return {
            "host": {
                "name": self.hostname,
                "os": self.os_name,
                "cpu_model": self.cpu_model,
                "uptime": int(3 * 3600 + 25 * 60 + t),
            },
            "cpu": {
                "percent": round(max(3.0, min(97.0, cpu)), 1),
                "cores": [round(c, 1) for c in cores],
                "temp": round(54 + 9 * math.sin(t / 5), 1),
                "load": [1.21, 0.98, 0.84],
            },
            "memory": {
                "total": 16 * GB,
                "used": int(16 * GB * mem_pct / 100),
                "percent": round(mem_pct, 1),
            },
            "net": {"down": round(down), "up": round(up)},
            "disks": [
                {"mount": "/", "total": 476 * GB, "used": 212 * GB, "percent": 44.5},
                {"mount": "/home", "total": 931 * GB, "used": 611 * GB, "percent": 65.6},
            ],
            "gpu": {
                "name": "Simulated GPU",
                "load": round(max(2.0, 35 + 30 * math.sin(t / 2.2)), 1),
                "mem_used": 3.1 * GB,
                "mem_total": 8 * GB,
                "temp": round(48 + 6 * math.sin(t / 6), 1),
            },
            "battery": None,
            "processes": [
                {"pid": 2211, "name": "firefox", "cpu": round(max(0.5, 12 + 8 * math.sin(t)), 1), "mem": 6.2},
                {"pid": 1873, "name": "niri", "cpu": round(max(0.5, 5 + 3 * math.sin(t / 2)), 1), "mem": 1.1},
                {"pid": 3320, "name": "spotify", "cpu": round(max(0.5, 4 + 2 * math.sin(t / 3)), 1), "mem": 3.4},
                {"pid": 4102, "name": "foot", "cpu": 1.4, "mem": 0.4},
                {"pid": 1442, "name": "pipewire", "cpu": 0.9, "mem": 0.2},
                {"pid": 1, "name": "systemd", "cpu": 0.1, "mem": 0.1},
            ],
        }


class DemoAudio:
    available = True

    def __init__(self) -> None:
        self.out = {"volume": 0.42, "muted": False}
        self.inp = {"volume": 0.8, "muted": True}

    async def snapshot(self) -> dict:
        return {"available": True, "output": dict(self.out), "input": dict(self.inp)}

    async def set_volume(self, value: float, source: bool = False) -> None:
        (self.inp if source else self.out)["volume"] = round(min(max(float(value), 0), 1), 3)

    async def toggle_mute(self, source: bool = False) -> None:
        target = self.inp if source else self.out
        target["muted"] = not target["muted"]


class DemoMedia:
    available = True
    art_file: Path | None = None

    def __init__(self) -> None:
        self.index = 0
        self.playing = True
        self.position = 37.0
        self._last = time.time()

    def _tick(self) -> None:
        now = time.time()
        if self.playing:
            self.position += now - self._last
        self._last = now
        length = _TRACKS[self.index][3]
        if self.position >= length:
            self.index = (self.index + 1) % len(_TRACKS)
            self.position = 0.0

    async def snapshot(self) -> dict:
        self._tick()
        title, artist, album, length = _TRACKS[self.index]
        return {
            "available": True,
            "active": True,
            "status": "playing" if self.playing else "paused",
            "player": "demo",
            "artist": artist,
            "title": title,
            "album": album,
            "art": None,
            "length": length,
            "position": round(self.position, 2),
        }

    async def command(self, name: str) -> None:
        self._tick()
        if name == "play_pause":
            self.playing = not self.playing
        elif name == "next":
            self.index, self.position = (self.index + 1) % len(_TRACKS), 0.0
        elif name == "previous":
            self.index, self.position = (self.index - 1) % len(_TRACKS), 0.0

    async def seek(self, seconds: float) -> None:
        self.position = max(float(seconds), 0.0)
        self._last = time.time()


class DemoNiri:
    available = True

    def __init__(self) -> None:
        self.focused_ws = 1
        self.focused_win = 1
        self.windows = [list(w) for w in _WINDOWS]

    async def snapshot(self) -> dict:
        workspaces = [
            {
                "id": i,
                "idx": i,
                "name": None,
                "output": "DP-1",
                "active": i == self.focused_ws,
                "focused": i == self.focused_ws,
                "urgent": False,
            }
            for i in range(1, 5)
        ]
        windows = [
            {
                "id": w[0],
                "title": w[2],
                "app_id": w[1],
                "workspace_id": w[3],
                "focused": w[0] == self.focused_win,
                "floating": False,
                "urgent": False,
            }
            for w in self.windows
        ]
        return {"available": True, "workspaces": workspaces, "windows": windows}

    async def focus_workspace(self, idx: int) -> None:
        self.focused_ws = int(idx)
        for w in self.windows:
            if w[3] == self.focused_ws:
                self.focused_win = w[0]
                break

    async def focus_window(self, window_id: int) -> None:
        for w in self.windows:
            if w[0] == int(window_id):
                self.focused_win, self.focused_ws = w[0], w[3]

    async def close_window(self, window_id: int) -> None:
        self.windows = [w for w in self.windows if w[0] != int(window_id)]

    async def simple(self, name: str) -> bool:
        from .niri import SIMPLE_ACTIONS

        return name in SIMPLE_ACTIONS


class DemoBrightness:
    available = True

    def __init__(self) -> None:
        self.percent = 70

    async def snapshot(self) -> dict:
        return {"available": True, "percent": self.percent}

    async def set(self, percent: float) -> None:
        self.percent = int(min(max(float(percent), 1), 100))


class DemoClipboard:
    available = True

    def __init__(self) -> None:
        self.text = "Hello from your PC (demo clipboard)"

    async def read(self) -> str:
        return self.text

    async def write(self, text: str) -> bool:
        self.text = text
        return True
