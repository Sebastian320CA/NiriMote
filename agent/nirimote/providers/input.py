"""Touchpad and keyboard injection.

Pointer, clicks, scrolling and key presses use ``ydotool`` (needs the ``ydotoold``
daemon and access to ``/dev/uinput``). Typing text prefers ``wtype`` because it
respects your keyboard layout, and falls back to ``ydotool type``.
"""

from __future__ import annotations

import asyncio

from ._exec import have, run

MAX_STEP = 400
MAX_TEXT = 500
FLUSH_INTERVAL = 0.03

# Linux input event codes.
KEYS: dict[str, int] = {
    "esc": 1, "backspace": 14, "tab": 15, "enter": 28, "space": 57,
    "up": 103, "down": 108, "left": 105, "right": 106,
    "home": 102, "end": 107, "pageup": 104, "pagedown": 109, "delete": 111, "insert": 110,
    "f1": 59, "f2": 60, "f3": 61, "f4": 62, "f5": 63, "f6": 64,
    "f7": 65, "f8": 66, "f9": 67, "f10": 68, "f11": 87, "f12": 88,
}
for _i, _c in enumerate("qwertyuiop"):
    KEYS[_c] = 16 + _i
for _i, _c in enumerate("asdfghjkl"):
    KEYS[_c] = 30 + _i
for _i, _c in enumerate("zxcvbnm"):
    KEYS[_c] = 44 + _i
for _i in range(1, 10):
    KEYS[str(_i)] = 1 + _i
KEYS["0"] = 11
MODIFIERS: dict[str, int] = {"ctrl": 29, "shift": 42, "alt": 56, "super": 125}
BUTTONS = {"left": 0xC0, "right": 0xC1, "middle": 0xC2}
BUTTON_DOWN = {"left": 0x40, "right": 0x41, "middle": 0x42}
BUTTON_UP = {"left": 0x80, "right": 0x81, "middle": 0x82}


class InputProvider:
    def __init__(self) -> None:
        self.pointer_ok = have("ydotool")
        self.typer = "wtype" if have("wtype") else ("ydotool" if have("ydotool") else None)
        self.available = self.pointer_ok or self.typer is not None
        self._dx = 0
        self._dy = 0
        self._wheel = 0
        self._task: asyncio.Task | None = None
        self.last_error = ""

    def info(self) -> dict:
        return {"available": self.available, "pointer": self.pointer_ok, "typing": self.typer is not None}

    # -- pointer ------------------------------------------------------------

    def move(self, dx: float, dy: float) -> None:
        self._dx += int(max(-MAX_STEP, min(MAX_STEP, dx)))
        self._dy += int(max(-MAX_STEP, min(MAX_STEP, dy)))
        self._kick()

    def scroll(self, amount: float) -> None:
        self._wheel += int(max(-20, min(20, amount)))
        self._kick()

    def _kick(self) -> None:
        if self.pointer_ok and (self._task is None or self._task.done()):
            self._task = asyncio.create_task(self._flush())

    async def _flush(self) -> None:
        while self._dx or self._dy or self._wheel:
            dx, dy, wheel = self._dx, self._dy, self._wheel
            self._dx = self._dy = self._wheel = 0
            if dx or dy:
                code, _ = await run("ydotool", "mousemove", "-x", str(dx), "-y", str(dy), timeout=1.5)
                self._note(code)
            if wheel:
                code, _ = await run("ydotool", "mousemove", "-w", "-x", "0", "-y", str(wheel), timeout=1.5)
                self._note(code)
            await asyncio.sleep(FLUSH_INTERVAL)

    def _note(self, code: int) -> None:
        self.last_error = "" if code == 0 else "ydotool failed (is ydotoold running?)"

    async def click(self, button: str = "left", count: int = 1) -> None:
        if button not in BUTTONS or not self.pointer_ok:
            return
        for _ in range(max(1, min(count, 3))):
            self._note((await run("ydotool", "click", hex(BUTTONS[button]), timeout=1.5))[0])

    async def button(self, button: str, down: bool) -> None:
        if button not in BUTTONS or not self.pointer_ok:
            return
        code = (BUTTON_DOWN if down else BUTTON_UP)[button]
        self._note((await run("ydotool", "click", hex(code), timeout=1.5))[0])

    # -- keyboard -----------------------------------------------------------

    async def key(self, name: str, mods: list[str]) -> bool:
        if not self.pointer_ok:
            return False
        code = KEYS.get(name.lower())
        mod_codes = [MODIFIERS[m] for m in mods if m in MODIFIERS]
        if code is None:
            return False
        seq = [f"{m}:1" for m in mod_codes] + [f"{code}:1", f"{code}:0"] + [f"{m}:0" for m in reversed(mod_codes)]
        self._note((await run("ydotool", "key", *seq, timeout=2.0))[0])
        return True

    async def text(self, text: str) -> bool:
        text = text[:MAX_TEXT]
        if not text or self.typer is None:
            return False
        if self.typer == "wtype":
            code, _ = await run("wtype", "--", text, timeout=5.0)
        else:
            code, _ = await run("ydotool", "type", "--", text, timeout=5.0)
        self._note(code)
        return code == 0
