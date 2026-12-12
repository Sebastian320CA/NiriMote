"""Command line interface: ``nirimote serve | code | devices``."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request

from . import __version__
from .config import Config, config_path


def _local_pairing(port: int) -> dict | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/local/pairing", timeout=3) as r:
            return json.loads(r.read())
    except (urllib.error.URLError, OSError, json.JSONDecodeError):
        return None


def _print_pairing(info: dict) -> None:
    print(f"\n  Pairing code: {info['code']}   (valid for 5 minutes, single use)")
    for url in info["urls"]:
        print(f"  Open on your phone browser: {url}")
    if info["urls"]:
        try:
            import qrcode

            qr = qrcode.QRCode(border=1)
            qr.add_data(info["urls"][0])
            qr.make(fit=True)
            print()
            qr.print_ascii(invert=True)
        except Exception:  # noqa: BLE001 - QR is a nicety only
            pass
    print("\n  In the NiriMote app, enter the PC address and this code.\n")


def cmd_serve(args: argparse.Namespace) -> int:
    import asyncio

    import uvicorn

    from .discovery import lan_addresses
    from .server import create_app

    config = Config()
    port = args.port or config["port"]
    config.data["port"] = port
    app = create_app(config, demo=args.demo, advertise_port=port)

    print(f"NiriMote agent {__version__}" + ("  [DEMO MODE: simulated data]" if args.demo else ""))
    print(f"  Config: {config_path()}")
    print(f"  Listening on {args.host}:{port}")
    for ip in lan_addresses():
        print(f"  LAN address: http://{ip}:{port}")
    code = app.state.auth.current_code()
    _print_pairing(
        {
            "code": code.value,
            "urls": [f"http://{ip}:{port}/?code={code.value}" for ip in lan_addresses()],
        }
    )
    server = uvicorn.Server(
        uvicorn.Config(app, host=args.host, port=port, log_level="warning", ws_max_size=256 * 1024)
    )
    asyncio.run(server.serve())
    return 0


def cmd_code(args: argparse.Namespace) -> int:
    config = Config()
    info = _local_pairing(args.port or config["port"])
    if info is None:
        print("Could not reach the agent. Is `nirimote serve` running?", file=sys.stderr)
        return 1
    _print_pairing(info)
    return 0


def cmd_devices(_: argparse.Namespace) -> int:
    config = Config()
    devices = config.get("devices", [])
    if not devices:
        print("No paired devices.")
    for device in devices:
        print(f"{device['id']}  {device['name']}")
    print("\nTo revoke a device, use the Settings tab in the app or remove it from:")
    print(f"  {config_path()}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nirimote", description="NiriMote desktop agent")
    parser.add_argument("--version", action="version", version=f"nirimote {__version__}")
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="run the agent (default)")
    serve.add_argument("--host", default="0.0.0.0", help="address to bind (default: all interfaces)")
    serve.add_argument("--port", type=int, default=0, help="TCP port (default: from config, 8765)")
    serve.add_argument("--demo", action="store_true", help="use simulated data (no niri needed)")
    serve.set_defaults(func=cmd_serve)

    code = sub.add_parser("code", help="show a pairing code from the running agent")
    code.add_argument("--port", type=int, default=0)
    code.set_defaults(func=cmd_code)

    devices = sub.add_parser("devices", help="list paired devices")
    devices.set_defaults(func=cmd_devices)

    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        args = parser.parse_args(["serve", *(argv or [])])
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
