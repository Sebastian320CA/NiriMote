"""System statistics (CPU, memory, disks, network, temperatures, GPU)."""

from __future__ import annotations

import asyncio
import glob
import os
import platform
import signal
import socket
import time
from pathlib import Path

import psutil

from ._exec import have, run

_PSEUDO_FS = {"tmpfs", "devtmpfs", "squashfs", "overlay", "efivarfs", "ramfs", "proc", "sysfs"}
_TEMP_PREFERENCE = ("coretemp", "k10temp", "zenpower", "cpu_thermal", "acpitz")


def _os_name() -> str:
    try:
        for line in Path("/etc/os-release").read_text().splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return platform.system()


class SystemProvider:
    def __init__(self) -> None:
        self.hostname = socket.gethostname()
        self.os_name = _os_name()
        self.cpu_model = self._cpu_model()
        self._last_net = psutil.net_io_counters()
        self._last_net_t = time.monotonic()
        self._procs: list[dict] = []
        self._procs_t = 0.0
        self._gpu: dict | None = None
        self._gpu_t = 0.0
        self._disks: list[dict] = []
        self._disks_t = 0.0
        psutil.cpu_percent(None)

    @staticmethod
    def _cpu_model() -> str:
        try:
            for line in Path("/proc/cpuinfo").read_text().splitlines():
                if line.lower().startswith("model name"):
                    return line.split(":", 1)[1].strip()
        except OSError:
            pass
        return platform.processor() or "CPU"

    def _temperature(self) -> float | None:
        try:
            sensors = psutil.sensors_temperatures()
        except (AttributeError, OSError):
            return None
        for name in _TEMP_PREFERENCE:
            if name in sensors and sensors[name]:
                return round(sensors[name][0].current, 1)
        for entries in sensors.values():
            if entries:
                return round(entries[0].current, 1)
        return None

    def _read_disks(self) -> list[dict]:
        disks, seen = [], set()
        for part in psutil.disk_partitions(all=False):
            if part.fstype in _PSEUDO_FS or part.device in seen:
                continue
            if part.mountpoint.startswith(("/boot", "/snap", "/var/lib/docker")):
                continue
            seen.add(part.device)
            try:
                usage = psutil.disk_usage(part.mountpoint)
            except OSError:
                continue
            disks.append(
                {
                    "mount": part.mountpoint,
                    "total": usage.total,
                    "used": usage.used,
                    "percent": round(usage.percent, 1),
                }
            )
        return disks[:4]

    def _read_processes(self) -> list[dict]:
        procs = []
        for proc in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent"]):
            info = proc.info
            if info["name"] is None:
                continue
            procs.append(
                {
                    "pid": info["pid"],
                    "name": info["name"][:28],
                    "cpu": round(info["cpu_percent"] or 0.0, 1),
                    "mem": round(info["memory_percent"] or 0.0, 1),
                }
            )
        procs.sort(key=lambda p: (p["cpu"], p["mem"]), reverse=True)
        return procs[:6]

    async def _read_gpu(self) -> dict | None:
        if have("nvidia-smi"):
            code, out = await run(
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                "--format=csv,noheader,nounits",
                timeout=2.0,
            )
            if code == 0 and out.strip():
                parts = [p.strip() for p in out.splitlines()[0].split(",")]
                try:
                    return {
                        "name": parts[0],
                        "load": float(parts[1]),
                        "mem_used": float(parts[2]) * 1024 * 1024,
                        "mem_total": float(parts[3]) * 1024 * 1024,
                        "temp": float(parts[4]),
                    }
                except (IndexError, ValueError):
                    return None
        for busy in glob.glob("/sys/class/drm/card*/device/gpu_busy_percent"):
            try:
                load = float(Path(busy).read_text().strip())
            except (OSError, ValueError):
                continue
            device = Path(busy).parent
            gpu = {"name": "AMD GPU", "load": load}
            try:
                gpu["mem_used"] = float((device / "mem_info_vram_used").read_text())
                gpu["mem_total"] = float((device / "mem_info_vram_total").read_text())
            except (OSError, ValueError):
                pass
            return gpu
        return None

    async def snapshot(self) -> dict:
        now = time.monotonic()
        net = psutil.net_io_counters()
        dt = max(now - self._last_net_t, 0.001)
        down = max(net.bytes_recv - self._last_net.bytes_recv, 0) / dt
        up = max(net.bytes_sent - self._last_net.bytes_sent, 0) / dt
        self._last_net, self._last_net_t = net, now

        loop = asyncio.get_running_loop()
        if now - self._procs_t > 3.0:
            self._procs = await loop.run_in_executor(None, self._read_processes)
            self._procs_t = now
        if now - self._gpu_t > 2.0:
            self._gpu = await self._read_gpu()
            self._gpu_t = now
        if now - self._disks_t > 30.0:
            self._disks = await loop.run_in_executor(None, self._read_disks)
            self._disks_t = now

        mem = psutil.virtual_memory()
        battery = None
        try:
            bat = psutil.sensors_battery()
            if bat is not None:
                battery = {"percent": round(bat.percent), "plugged": bool(bat.power_plugged)}
        except (AttributeError, OSError):
            pass

        try:
            load = os.getloadavg()
        except OSError:
            load = (0.0, 0.0, 0.0)

        return {
            "host": {
                "name": self.hostname,
                "os": self.os_name,
                "cpu_model": self.cpu_model,
                "uptime": int(time.time() - psutil.boot_time()),
            },
            "cpu": {
                "percent": psutil.cpu_percent(None),
                "cores": psutil.cpu_percent(None, percpu=True),
                "temp": self._temperature(),
                "load": [round(v, 2) for v in load],
            },
            "memory": {
                "total": mem.total,
                "used": mem.total - mem.available,
                "percent": round(mem.percent, 1),
            },
            "net": {"down": round(down), "up": round(up)},
            "disks": self._disks,
            "gpu": self._gpu,
            "battery": battery,
            "processes": self._procs,
        }


def end_process(pid: int) -> str:
    """Politely ask one of *your own* processes to quit (SIGTERM). Returns an error text or ''."""
    if pid <= 1 or pid == os.getpid():
        return "not allowed"
    try:
        proc = psutil.Process(pid)
        if proc.uids().real != os.getuid():
            return "not your process"
        # Never end the agent's own parents (shell, service manager, compositor session leader).
        if pid in {p.pid for p in psutil.Process(os.getpid()).parents()}:
            return "not allowed"
        os.kill(pid, signal.SIGTERM)
    except psutil.NoSuchProcess:
        return "process already gone"
    except (psutil.AccessDenied, PermissionError):
        return "access denied"
    return ""
