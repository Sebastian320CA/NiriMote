"""niri integration through ``niri msg --json``.

Only a fixed allowlist of niri actions can be triggered, and numeric ids are
validated before they reach the command line.
"""

from __future__ import annotations

import json
import os

from ._exec import have, run

# Actions the phone may trigger. Values are argv fragments after ``niri msg action``.
SIMPLE_ACTIONS: dict[str, list[str]] = {
    "toggle-overview": ["toggle-overview"],
    "screenshot": ["screenshot"],
    "maximize-column": ["maximize-column"],
    "fullscreen-window": ["fullscreen-window"],
    "toggle-window-floating": ["toggle-window-floating"],
    "focus-column-left": ["focus-column-left"],
    "focus-column-right": ["focus-column-right"],
    "focus-workspace-up": ["focus-workspace-up"],
    "focus-workspace-down": ["focus-workspace-down"],
    "power-off-monitors": ["power-off-monitors"],
}


class NiriProvider:
    available = have("niri") and bool(os.environ.get("NIRI_SOCKET"))

    async def _json(self, what: str) -> list | dict | None:
        code, out = await run("niri", "msg", "--json", what, timeout=2.0)
        if code != 0 or not out.strip():
            return None
        try:
            return json.loads(out)
        except json.JSONDecodeError:
            return None

    async def snapshot(self) -> dict:
        if not self.available:
            return {"available": False}
        workspaces = await self._json("workspaces")
        windows = await self._json("windows")
        if workspaces is None or windows is None:
            return {"available": False}

        out_ws = [
            {
                "id": ws["id"],
                "idx": ws["idx"],
                "name": ws.get("name"),
                "output": ws.get("output"),
                "active": bool(ws.get("is_active")),
                "focused": bool(ws.get("is_focused")),
                "urgent": bool(ws.get("is_urgent")),
            }
            for ws in workspaces
        ]
        out_win = [
            {
                "id": w["id"],
                "title": (w.get("title") or "")[:120],
                "app_id": w.get("app_id") or "",
                "workspace_id": w.get("workspace_id"),
                "focused": bool(w.get("is_focused")),
                "floating": bool(w.get("is_floating")),
                "urgent": bool(w.get("is_urgent")),
            }
            for w in windows
        ]
        out_ws.sort(key=lambda w: (w["output"] or "", w["idx"]))
        return {"available": True, "workspaces": out_ws, "windows": out_win}

    async def _action(self, *args: str) -> None:
        await run("niri", "msg", "action", *args, timeout=3.0)

    async def focus_workspace(self, idx: int) -> None:
        await self._action("focus-workspace", str(int(idx)))

    async def focus_window(self, window_id: int) -> None:
        await self._action("focus-window", "--id", str(int(window_id)))

    async def close_window(self, window_id: int) -> None:
        await self._action("close-window", "--id", str(int(window_id)))

    async def move_window(self, window_id: int, idx: int) -> None:
        await self._action(
            "move-window-to-workspace", "--window-id", str(int(window_id)), "--focus", "false", str(int(idx))
        )

    async def simple(self, name: str) -> bool:
        argv = SIMPLE_ACTIONS.get(name)
        if argv is None:
            return False
        await self._action(*argv)
        return True
