"""FastAPI application: REST, WebSocket and the bundled web panel."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .auth import Auth
from .config import Config
from .discovery import Advertiser, lan_addresses
from .hub import Hub

WEB_DIR = Path(__file__).parent / "web"
AUTH_TIMEOUT_SECONDS = 8
MAX_WS_MESSAGE_BYTES = 128 * 1024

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


def create_app(config: Config, demo: bool = False, advertise_port: int | None = None) -> FastAPI:
    auth = Auth(config)
    hub = Hub(config, demo_mode=demo)
    advertiser = Advertiser(config.get("device_name") or hub.system.hostname, advertise_port or config["port"])

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        hub.start()
        await advertiser.start()
        try:
            yield
        finally:
            await advertiser.stop()
            await hub.stop()

    app = FastAPI(title="NiriMote agent", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.auth, app.state.hub, app.state.config = auth, hub, config

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if not request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    def require_device(authorization: str | None = Header(default=None)) -> dict:
        scheme, _, token = (authorization or "").partition(" ")
        device = auth.verify(token) if scheme.lower() == "bearer" else None
        if device is None:
            raise HTTPException(status_code=401, detail="unauthorized")
        return device

    # -- public -----------------------------------------------------------

    @app.get("/api/info")
    async def info() -> dict:
        return {"app": "nirimote", "version": __version__, "name": hub.system.hostname, "demo": demo}

    @app.post("/api/pair")
    async def pair(body: PairRequest) -> dict:
        result = auth.pair(body.code, body.name)
        if result is None:
            await asyncio.sleep(0.6)  # slow down guessing
            raise HTTPException(status_code=401, detail="invalid or expired code")
        return result

    @app.get("/api/local/pairing")
    async def local_pairing(request: Request) -> dict:
        host = request.client.host if request.client else ""
        if host not in ("127.0.0.1", "::1"):
            raise HTTPException(status_code=403, detail="local access only")
        code = auth.current_code()
        port = config["port"]
        return {
            "code": code.value,
            "expires_at": code.expires_at,
            "urls": [f"http://{ip}:{port}/?code={code.value}" for ip in lan_addresses()],
            "port": port,
        }

    # -- authenticated ----------------------------------------------------

    @app.get("/api/state")
    async def state(_: dict = Depends(require_device)) -> dict:
        return hub.latest or await hub.collect()

    @app.post("/api/action")
    async def action(body: ActionRequest, _: dict = Depends(require_device)) -> JSONResponse:
        result = await hub.dispatch(body.name, body.args)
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
                kind = msg.get("t")
                if kind == "ping":
                    await ws.send_json({"t": "pong"})
                elif kind == "action":
                    result = await hub.dispatch(str(msg.get("name", "")), msg.get("args"))
                    await ws.send_json({"t": "ack", "id": msg.get("id"), **result})
        except WebSocketDisconnect:
            pass
        finally:
            hub.clients.discard(ws)

    # Static web panel (must be mounted last).
    @app.get("/healthz")
    async def healthz() -> dict:
        return {"ok": True}

    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app


async def _close(ws: WebSocket, code: int) -> None:
    try:
        await ws.close(code=code)
    except RuntimeError:
        pass
