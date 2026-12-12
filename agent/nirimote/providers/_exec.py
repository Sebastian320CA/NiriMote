"""Small async subprocess helpers."""

from __future__ import annotations

import asyncio
import shutil


def have(binary: str) -> bool:
    return shutil.which(binary) is not None


async def run(
    *argv: str, timeout: float = 3.0, stdin: bytes | None = None, capture: bool = True
) -> tuple[int, str]:
    """Run a program (no shell) and return ``(returncode, stdout)``.

    Never raises for a missing program or a timeout; returns ``(127, "")`` or
    ``(124, "")`` instead so callers can degrade gracefully. Pass
    ``capture=False`` for programs that fork and keep stdout open (``wl-copy``).
    """
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE if capture else asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except (FileNotFoundError, PermissionError):
        return 127, ""
    try:
        out, _ = await asyncio.wait_for(proc.communicate(stdin), timeout=timeout)
    except asyncio.TimeoutError:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        return 124, ""
    return proc.returncode or 0, (out or b"").decode("utf-8", "replace")


async def run_shell(command: str, timeout: float = 5.0) -> int:
    """Run a user-configured shell command, detached from the agent's output."""
    try:
        proc = await asyncio.create_subprocess_shell(
            command,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        return 127
    try:
        return await asyncio.wait_for(proc.wait(), timeout=timeout)
    except asyncio.TimeoutError:
        # Long-running launchers (GUI apps) keep running; we just stop waiting.
        return 0


async def run_bytes(*argv: str, timeout: float = 5.0, max_bytes: int = 8 * 1024 * 1024) -> tuple[int, bytes]:
    """Like :func:`run` but returns raw stdout bytes (for images)."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except (FileNotFoundError, PermissionError):
        return 127, b""
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        return 124, b""
    if len(out) > max_bytes:
        return 1, b""
    return proc.returncode or 0, out
