"""LAN helpers: address listing and mDNS advertisement."""

from __future__ import annotations

import socket

import psutil

SERVICE_TYPE = "_nirimote._tcp.local."


def lan_addresses() -> list[str]:
    """Private IPv4 addresses of this machine (no loopback, no link-local)."""
    found: list[str] = []
    for addrs in psutil.net_if_addrs().values():
        for addr in addrs:
            if addr.family != socket.AF_INET:
                continue
            ip = addr.address
            if ip.startswith(("127.", "169.254.")):
                continue
            found.append(ip)
    return found


class Advertiser:
    """Advertises the agent as ``_nirimote._tcp`` so the phone can find it."""

    def __init__(self, name: str, port: int, tls: bool = False) -> None:
        self.name = name
        self.port = port
        self.tls = tls
        self._zc = None
        self._info = None

    async def start(self) -> bool:
        try:
            from zeroconf import ServiceInfo
            from zeroconf.asyncio import AsyncZeroconf
        except ImportError:
            return False
        addresses = [socket.inet_aton(ip) for ip in lan_addresses()]
        if not addresses:
            return False
        try:
            self._zc = AsyncZeroconf()
            self._info = ServiceInfo(
                SERVICE_TYPE,
                f"{self.name}.{SERVICE_TYPE}",
                addresses=addresses,
                port=self.port,
                properties={"v": "2", "tls": "1" if self.tls else "0"},
            )
            await self._zc.async_register_service(self._info)
            return True
        except Exception:  # noqa: BLE001 - discovery is optional
            self._zc = None
            return False

    async def stop(self) -> None:
        if self._zc is not None:
            try:
                if self._info is not None:
                    await self._zc.async_unregister_service(self._info)
                await self._zc.async_close()
            except Exception:  # noqa: BLE001
                pass
