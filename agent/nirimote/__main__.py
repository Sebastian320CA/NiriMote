"""Command line interface: ``nirimote serve | code | devices | revoke``."""

from __future__ import annotations

import argparse
import json
import logging
import ssl
import sys
import time
import urllib.error
import urllib.request

from . import __version__
from .config import Config, config_path


def _setup_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s [audit] %(message)s", "%H:%M:%S"))
    audit = logging.getLogger("nirimote.audit")
    audit.setLevel(logging.INFO)
    audit.addHandler(handler)
    audit.propagate = False


def _local_call(port: int, path: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict | list]:
    """Call the running agent from the same PC. Tries HTTPS (verified against our own
    certificate), then plain HTTP for agents started with --no-tls."""
    from .tls import cert_paths

    data = json.dumps(body).encode() if body is not None else None
    headers = {"X-NiriMote-Local": "1", "Content-Type": "application/json"}
    cert_path, _ = cert_paths()
    attempts: list[tuple[str, ssl.SSLContext | None]] = []
    if cert_path.exists():
        attempts.append(("https", ssl.create_default_context(cafile=str(cert_path))))
    attempts.append(("http", None))
    last: Exception | None = None
    for scheme, ctx in attempts:
        req = urllib.request.Request(f"{scheme}://127.0.0.1:{port}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=4, context=ctx) as response:
                return response.status, json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as err:
            try:
                return err.code, json.loads(err.read() or b"{}")
            except json.JSONDecodeError:
                return err.code, {}
        except (urllib.error.URLError, OSError, ssl.SSLError) as err:
            last = err
    raise ConnectionError(str(last))


def _fmt_fingerprint(full_hex: str | None) -> str:
    from .tls import short_fingerprint

    return short_fingerprint(full_hex) if full_hex else ""


def _print_pairing(info: dict) -> None:
    left = max(0, int(info["expires_at"] - time.time()))
    print(f"\n  Pairing code: {info['code']}   (valid for {left // 60}:{left % 60:02d}, single use)")
    if info.get("fingerprint"):
        print(f"  Certificate fingerprint: {_fmt_fingerprint(info['fingerprint'])}")
        print("  The app shows the same fingerprint. Only continue if they match.")
    else:
        print("  WARNING: this agent runs without TLS (plain HTTP). Use it only on a network you trust.")
    for url in info["urls"]:
        print(f"  Browser address: {url}")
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
    from .tls import ensure_certificate, fingerprint

    _setup_logging()
    config = Config()
    port = args.port or config["port"]
    config.data["port"] = port
    use_tls = bool(config.get("tls", True)) and not args.no_tls
    ips = lan_addresses()

    cert_file = key_file = None
    fp = None
    if use_tls:
        cert_file, key_file = ensure_certificate(ips)
        fp = fingerprint(cert_file)
    app = create_app(config, demo=args.demo, advertise_port=port, tls=use_tls, fingerprint=fp)
    scheme = "https" if use_tls else "http"

    print(f"NiriMote agent {__version__}" + ("  [DEMO MODE: simulated data]" if args.demo else ""))
    print(f"  Config: {config_path()}")
    print(f"  Listening on {args.host}:{port} ({'TLS, pinned certificate' if use_tls else 'PLAIN HTTP, not encrypted'})")
    for ip in ips:
        print(f"  LAN address: {scheme}://{ip}:{port}")
    if use_tls:
        print(f"  Certificate fingerprint: {_fmt_fingerprint(fp)}")
    else:
        print("  WARNING: TLS is off. Anyone on your network could read the traffic and steal the token.")

    auth = app.state.auth
    if not config.data["devices"]:
        window = auth.open_pairing()
        _print_pairing(
            {
                "code": window.code,
                "expires_at": window.expires_at,
                "fingerprint": fp,
                "urls": [f"{scheme}://{ip}:{port}/?code={window.code}" for ip in ips],
            }
        )
    else:
        print(f"\n  {len(config.data['devices'])} paired device(s). Pairing is closed.")
        print("  To add a phone, run:  nirimote code\n")

    options: dict = {"host": args.host, "port": port, "log_level": "warning", "ws_max_size": 256 * 1024}
    if use_tls:
        options.update(ssl_certfile=str(cert_file), ssl_keyfile=str(key_file))
    asyncio.run(uvicorn.Server(uvicorn.Config(app, **options)).serve())
    return 0


def cmd_code(args: argparse.Namespace) -> int:
    config = Config()
    port = args.port or config["port"]
    try:
        status, info = _local_call(port, "/api/local/pairing/open", "POST", {})
    except ConnectionError:
        print("Could not reach the agent. Is `nirimote serve` running?", file=sys.stderr)
        return 1
    if status == 429:
        print("Pairing is locked for a while after too many wrong codes. Wait a few minutes and try again (details in the agent log).", file=sys.stderr)
        return 1
    if status != 200:
        print(f"The agent refused the request ({status}).", file=sys.stderr)
        return 1
    _print_pairing(info)
    return 0


def cmd_devices(args: argparse.Namespace) -> int:
    config = Config()
    port = args.port or config["port"]
    try:
        _, devices = _local_call(port, "/api/local/devices")
    except ConnectionError:
        devices = [
            {"id": d["id"], "name": d["name"], "created": d["created"], "last_seen": d.get("last_seen", d["created"])}
            for d in config.get("devices", [])
        ]
    if not devices:
        print("No paired devices.")
        return 0
    for d in devices:
        seen = time.strftime("%Y-%m-%d %H:%M", time.localtime(d.get("last_seen", d["created"])))
        print(f"{d['id']}  {d['name']:<24} last seen {seen}")
    print("\nRevoke one with:  nirimote revoke ID    (or  nirimote revoke --all)")
    return 0


def cmd_revoke(args: argparse.Namespace) -> int:
    config = Config()
    port = args.port or config["port"]
    body = {"all": True} if args.all else {"id": args.id}
    if not args.all and not args.id:
        print("Give a device id, or use --all.", file=sys.stderr)
        return 2
    try:
        status, result = _local_call(port, "/api/local/revoke", "POST", body)
    except ConnectionError:
        # Agent is not running: edit the file directly.
        before = len(config.data["devices"])
        config.data["devices"] = [] if args.all else [d for d in config.data["devices"] if d["id"] != args.id]
        config.save()
        print(f"Revoked {before - len(config.data['devices'])} device(s) in the config file.")
        return 0
    if status == 200:
        print(f"Revoked {result.get('revoked', 0)} device(s). Connected phones are disconnected on their next action.")
        return 0
    print("No such device.", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nirimote", description="NiriMote desktop agent")
    parser.add_argument("--version", action="version", version=f"nirimote {__version__}")
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="run the agent (default)")
    serve.add_argument("--host", default="0.0.0.0", help="address to bind (default: all interfaces)")
    serve.add_argument("--port", type=int, default=0, help="TCP port (default: from config, 8765)")
    serve.add_argument("--demo", action="store_true", help="use simulated data (no niri needed)")
    serve.add_argument("--no-tls", action="store_true", help="serve plain HTTP (not recommended)")
    serve.set_defaults(func=cmd_serve)

    code = sub.add_parser("code", help="open a 2-minute pairing window and show the code")
    code.add_argument("--port", type=int, default=0)
    code.set_defaults(func=cmd_code)

    devices = sub.add_parser("devices", help="list paired phones")
    devices.add_argument("--port", type=int, default=0)
    devices.set_defaults(func=cmd_devices)

    revoke = sub.add_parser("revoke", help="remove a paired phone")
    revoke.add_argument("id", nargs="?", help="device id from `nirimote devices`")
    revoke.add_argument("--all", action="store_true", help="remove every paired phone")
    revoke.add_argument("--port", type=int, default=0)
    revoke.set_defaults(func=cmd_revoke)

    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        args = parser.parse_args(["serve", *(argv or [])])
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
