"""FastAPI application: REST, WebSocket and the bundled web panel."""

from __future__ import annotations

import asyncio
import json
import logging
import urllib.parse
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .auth import Auth, PairError
from .config import Config
from .discovery import Advertiser, lan_addresses
from .hub import Hub
from .providers.extras import safe_filename

audit = logging.getLogger("nirimote.audit")

WEB_DIR = Path(__file__).parent / "web"
AUTH_TIMEOUT_SECONDS = 8
MAX_WS_MESSAGE_BYTES = 128 * 1024
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]", "::1"}

CSP = (
    "default-src 'self'; "
    "img-src 'self' data: blob: https:; "
    "style-src 'self' 'unsafe-inline'; "
    "connect-src 'self' ws: wss:; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)


class PairRequest(BaseModel):
    code: str = Field(min_length=1, max_length=16)
    name: str = Field(default="Phone", max_length=40)


class ActionRequest(BaseModel):
    name: str = Field(max_length=64)
    args: dict = Field(default_factory=dict)


class RevokeRequest(BaseModel):
    id: str | None = Field(default=None, max_length=32)
    all: bool = False


def pairing_urls(scheme: str, code: str, port: int) -> list[str]:
    return [f"{scheme}://{ip}:{port}/?code={code}" for ip in lan_addresses()]


def create_app(
    config: Config,
    demo: bool = False,
    advertise_port: int | None = None,
    tls: bool = False,
    fingerprint: str | None = None,
) -> FastAPI:
    auth = Auth(config)
    hub = Hub(config, demo_mode=demo)
    hub.tls = tls
    scheme = "https" if tls else "http"
    advertiser = Advertiser(config.get("device_name") or hub.system.hostname, advertise_port or config["port"], tls)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        hub.start()
        await advertiser.start()
        try:
            yield
        finally:
            auth.flush()
            await advertiser.stop()
            await hub.stop()

    app = FastAPI(title="NiriMote agent", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.auth, app.state.hub, app.state.config = auth, hub, config
    app.state.scheme, app.state.fingerprint = scheme, fingerprint

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        if tls:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        if not request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    def client_ip(request: Request) -> str:
        return request.client.host if request.client else "?"

    def require_device(authorization: str | None = Header(default=None)) -> dict:
        scheme_, _, token = (authorization or "").partition(" ")
        device = auth.verify(token) if scheme_.lower() == "bearer" else None
        if device is None:
            raise HTTPException(status_code=401, detail="unauthorized")
        return device

    def require_local(request: Request, x_nirimote_local: str | None = Header(default=None)) -> None:
        """Owner-only endpoints: loopback client, loopback Host, and a custom header.

        The Host check blocks DNS rebinding; the custom header forces a CORS preflight, so a
        web page open on the PC cannot call these endpoints.
        """
        host_header = request.headers.get("host") or ""
        host = host_header
        if ":" in host_header and not host_header.endswith("]"):
            host = host_header[: host_header.rfind(":")]
        if client_ip(request) not in ("127.0.0.1", "::1") or host not in LOCAL_HOSTS or x_nirimote_local != "1":
            raise HTTPException(status_code=403, detail="local access only")

    def pairing_payload(window) -> dict:
        port = config["port"]
        return {
            "open": True,
            "code": window.code,
            "expires_at": window.expires_at,
            "urls": pairing_urls(scheme, window.code, port),
            "port": port,
            "tls": tls,
            "fingerprint": fingerprint,
        }

    # -- public -----------------------------------------------------------

    @app.get("/api/info")
    async def info() -> dict:
        return {"app": "nirimote", "version": __version__, "name": hub.system.hostname, "demo": demo, "tls": tls}

    @app.post("/api/pair")
    async def pair(body: PairRequest, request: Request) -> dict:
        try:
            return auth.pair(body.code, body.name, client_ip(request))
        except PairError as err:
            if err.kind == "invalid":
                await asyncio.sleep(0.6)  # slow down guessing
                raise HTTPException(status_code=401, detail="invalid_code")
            if err.kind == "locked":
                raise HTTPException(status_code=429, detail="locked", headers={"Retry-After": str(err.retry_after)})
            raise HTTPException(status_code=403, detail="pairing_closed")

    # -- owner only (from the PC itself) -----------------------------------

    @app.get("/api/local/pairing", dependencies=[Depends(require_local)])
    async def local_pairing_status() -> dict:
        window = auth.current_window()
        if window is None:
            return {"open": False, "locked_for": auth.locked_for(), "fingerprint": fingerprint, "tls": tls}
        return pairing_payload(window)

    @app.post("/api/local/pairing/open", dependencies=[Depends(require_local)])
    async def local_pairing_open() -> dict:
        try:
            return pairing_payload(auth.open_pairing())
        except PairError as err:
            raise HTTPException(status_code=429, detail="locked", headers={"Retry-After": str(err.retry_after)})

    @app.get("/api/local/devices", dependencies=[Depends(require_local)])
    async def local_devices() -> list[dict]:
        return auth.devices()

    @app.post("/api/local/revoke", dependencies=[Depends(require_local)])
    async def local_revoke(body: RevokeRequest) -> dict:
        if body.all:
            return {"revoked": auth.revoke_all()}
        if body.id and auth.revoke(body.id):
            return {"revoked": 1}
        raise HTTPException(status_code=404, detail="device not found")

    # -- authenticated ----------------------------------------------------

    @app.get("/api/state")
    async def state(_: dict = Depends(require_device)) -> dict:
        return hub.latest or await hub.collect()

    @app.post("/api/action")
    async def action(body: ActionRequest, device: dict = Depends(require_device)) -> JSONResponse:
        result = await hub.dispatch(body.name, body.args, device["name"])
        return JSONResponse(result, status_code=200 if result.get("ok") else 400)

    @app.get("/api/devices")
    async def devices(_: dict = Depends(require_device)) -> list[dict]:
        return auth.devices()

    @app.delete("/api/devices/{device_id}")
    async def revoke(device_id: str, _: dict = Depends(require_device)) -> dict:
        if not auth.revoke(device_id):
            raise HTTPException(status_code=404, detail="device not found")
        return {"ok": True}

    @app.get("/api/media/art")
    async def media_art(_: dict = Depends(require_device)) -> FileResponse:
        path = getattr(hub.media, "art_file", None)
        if path is None:
            raise HTTPException(status_code=404, detail="no artwork")
        return FileResponse(path, headers={"Cache-Control": "private, max-age=60"})

    @app.get("/api/screen")
    async def screen(device: dict = Depends(require_device)) -> Response:
        if not config.allowed("screen_preview"):
            raise HTTPException(status_code=403, detail="screen preview is disabled on this PC")
        data = await hub.screen.capture()
        if not data:
            raise HTTPException(status_code=503, detail="screen capture unavailable (is grim installed?)")
        return Response(data, media_type=getattr(hub.screen, "mime", "image/jpeg"), headers={"Cache-Control": "no-store"})

    @app.put("/api/upload")
    async def upload(request: Request, device: dict = Depends(require_device)) -> dict:
        if not config.allowed("upload"):
            raise HTTPException(status_code=403, detail="uploads are disabled on this PC")
        name = safe_filename(urllib.parse.unquote(request.headers.get("x-filename", "file")))
        limit = int(config.get("max_upload_mb", 200)) * 1024 * 1024
        declared = int(request.headers.get("content-length") or 0)
        if declared > limit:
            raise HTTPException(status_code=413, detail="file too large")
        directory = Path(str(config.get("upload_dir", "~/Downloads/NiriMote"))).expanduser()
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError:
            raise HTTPException(status_code=500, detail="cannot write to the upload folder on the PC")

        target, size, handle = None, 0, None
        stem, suffix = Path(name).stem, Path(name).suffix
        try:
            for n in range(0, 1000):
                candidate = directory / (name if n == 0 else f"{stem}-{n}{suffix}")
                try:
                    handle = open(candidate, "xb")  # exclusive: never overwrite an existing file
                    target = candidate
                    break
                except FileExistsError:
                    continue
                except OSError:
                    raise HTTPException(status_code=500, detail="cannot write to the upload folder on the PC")
            if handle is None or target is None:
                raise HTTPException(status_code=409, detail="could not pick a file name")
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise HTTPException(status_code=413, detail="file too large")
                handle.write(chunk)
        except HTTPException:
            if handle:
                handle.close()
                handle = None
            if target:
                target.unlink(missing_ok=True)
            raise
        finally:
            if handle:
                handle.close()
        audit.info("upload %s (%d bytes) by %s", target.name, size, device["name"])
        return {"ok": True, "name": target.name, "size": size}

    # -- websocket --------------------------------------------------------

    @app.websocket("/ws")
    async def websocket(ws: WebSocket) -> None:
        await ws.accept()
        try:
            first = await asyncio.wait_for(ws.receive_text(), timeout=AUTH_TIMEOUT_SECONDS)
            message = json.loads(first) if len(first) < 2048 else {}
        except (asyncio.TimeoutError, WebSocketDisconnect, json.JSONDecodeError):
            await _close(ws, 4000)
            return
        device = auth.verify(message.get("token")) if message.get("t") == "auth" else None
        if device is None:
            await _close(ws, 4001)  # tells the UI to forget its token
            return

        audit.info("session started: %s", device["name"])
        await ws.send_json({**hub.hello(), "device": device["name"], "device_id": device["id"]})
        await ws.send_json(hub.latest or await hub.collect())
        hub.clients.add(ws)
        try:
            while True:
                raw = await ws.receive_text()
                if len(raw) > MAX_WS_MESSAGE_BYTES:
                    await _close(ws, 1009)
                    return
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if device["id"] not in {d["id"] for d in config.data["devices"]}:
                    await _close(ws, 4001)  # revoked while connected
                    return
                kind = msg.get("t")
                if kind == "ping":
                    await ws.send_json({"t": "pong"})
                elif kind == "action":
                    result = await hub.dispatch(str(msg.get("name", "")), msg.get("args"), device["name"])
                    if msg.get("id"):  # fire-and-forget actions use id 0 and get no reply
                        await ws.send_json({"t": "ack", "id": msg.get("id"), **result})
        except WebSocketDisconnect:
            pass
        finally:
            hub.clients.discard(ws)
            audit.info("session ended: %s", device["name"])

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"ok": True}

    # Static web panel (must be mounted last).
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app


async def _close(ws: WebSocket, code: int) -> None:
    try:
        await ws.close(code=code)
    except RuntimeError:
        pass
