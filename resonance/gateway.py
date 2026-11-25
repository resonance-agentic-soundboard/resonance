import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Optional

import httpx
import websockets
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__
from .paths import ServiceDirs, get_resource_root
from .runtimes import ensure_deno_runtime, get_runtime_status
from .supervisor import ResonanceSupervisor

_HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
}


class ShellModeRequest(BaseModel):
    mode: str = "local"  # "local" | "remote"
    remoteUrl: str = ""
    stopLocalWorkers: bool = True


def _load_desktop_prefs(dirs: ServiceDirs) -> Dict[str, Any]:
    if dirs.desktop_config.is_file():
        try:
            data = json.loads(dirs.desktop_config.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {"mode": "local", "remoteUrl": "", "minimizeToTray": True}


def _save_desktop_prefs(dirs: ServiceDirs, data: Dict[str, Any]) -> None:
    try:
        dirs.desktop_config.parent.mkdir(parents=True, exist_ok=True)
        dirs.desktop_config.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception:
        pass


def create_gateway_app(
    *,
    dirs: ServiceDirs,
    supervisor: Optional[ResonanceSupervisor] = None,
    worker_host: str = "127.0.0.1",
    bot_port: int = 8443,
    agent_port: int = 8444,
    videology_port: int = 8445,
    app_mode: str = "cli",
    on_mode_changed: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> FastAPI:
    res_root = get_resource_root()
    web_dir = res_root / "web"
    soundboard_dir = res_root / "modules" / "soundboard"
    bot_web_dir = res_root / "modules" / "bot" / "web"
    agent_web_dir = res_root / "modules" / "agent" / "web"
    videology_web_dir = res_root / "modules" / "videology" / "web"

    service_targets = {
        "bot": f"http://{worker_host}:{bot_port}",
        "agent": f"http://{worker_host}:{agent_port}",
        "videology": f"http://{worker_host}:{videology_port}",
    }

    state_box: Dict[str, Any] = {
        "http_client": None,
        "monitor_task": None,
        "prefs": _load_desktop_prefs(dirs),
    }

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        state_box["http_client"] = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=5.0, read=None, write=30.0, pool=10.0),
            follow_redirects=False,
        )
        if supervisor is not None:
            mode = state_box["prefs"].get("mode", "local")
            if app_mode == "cli" or mode == "local":
                supervisor.start_all()
            state_box["monitor_task"] = asyncio.create_task(supervisor.monitor_loop())
        try:
            yield
        finally:
            if state_box["monitor_task"] is not None:
                state_box["monitor_task"].cancel()
                try:
                    await state_box["monitor_task"]
                except asyncio.CancelledError:
                    pass
            if supervisor is not None:
                supervisor.stop_all()
            if state_box["http_client"] is not None:
                await state_box["http_client"].aclose()

    gateway = FastAPI(title="Resonance Unified Gateway", version=__version__, lifespan=lifespan)
    gateway.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @gateway.middleware("http")
    async def no_cache_static_middleware(request: Request, call_next):
        response = await call_next(request)
        p = request.url.path
        if p == "/" or p.startswith("/css/") or p.startswith("/js/") or p.startswith("/modules/"):
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response

    @gateway.get("/api/shell/status")
    async def shell_status():
        prefs = _load_desktop_prefs(dirs)
        state_box["prefs"] = prefs
        sup_snap = supervisor.status_snapshot() if supervisor else {"workers": {}}
        return {
            "gateway": True,
            "version": __version__,
            "appMode": app_mode,
            "mode": prefs.get("mode", "local") if app_mode == "desktop" else "local",
            "remoteUrl": prefs.get("remoteUrl", ""),
            "minimizeToTray": bool(prefs.get("minimizeToTray", True)),
            "dataRoot": str(dirs.root),
            "ports": {
                "bot": bot_port,
                "agent": agent_port,
                "videology": videology_port,
            },
            "workers": sup_snap.get("workers", {}),
            "runtimes": get_runtime_status(data_root=dirs.root),
        }

    @gateway.post("/api/shell/mode")
    async def set_shell_mode(req: ShellModeRequest):
        mode = "remote" if (req.mode or "").strip().lower() == "remote" else "local"
        remote_url = (req.remoteUrl or "").strip().rstrip("/")
        if mode == "remote" and not remote_url:
            raise HTTPException(status_code=400, detail="Remote server URL is required for remote mode.")

        prefs = _load_desktop_prefs(dirs)
        prefs["mode"] = mode
        if remote_url:
            prefs["remoteUrl"] = remote_url
        _save_desktop_prefs(dirs, prefs)
        state_box["prefs"] = prefs

        if supervisor is not None:
            if mode == "remote" and req.stopLocalWorkers:
                await asyncio.to_thread(supervisor.stop_all)
            elif mode == "local":
                await asyncio.to_thread(supervisor.start_all)

        if callable(on_mode_changed):
            try:
                on_mode_changed(prefs)
            except Exception:
                pass

        return {
            "status": "ok",
            "mode": mode,
            "remoteUrl": prefs.get("remoteUrl", ""),
            "workers": supervisor.status_snapshot().get("workers", {}) if supervisor else {},
        }

    @gateway.post("/api/shell/runtimes/deno")
    async def install_deno_runtime():
        try:
            path = await asyncio.to_thread(ensure_deno_runtime, dirs.root)
            return {"status": "ready", "path": path, "runtimes": get_runtime_status(data_root=dirs.root)}
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Failed to install Deno runtime: {exc}")

    async def _proxy_http(request: Request, service: str, upstream_path: str):
        base = service_targets.get(service)
        if not base:
            raise HTTPException(status_code=404, detail=f"Unknown service '{service}'")
        client: httpx.AsyncClient = state_box["http_client"]
        target_url = f"{base}/{upstream_path.lstrip('/')}"
        if request.url.query:
            target_url = f"{target_url}?{request.url.query}"

        headers = {k: v for k, v in request.headers.items() if k.lower() not in _HOP_BY_HOP}
        body = await request.body()

        try:
            req = client.build_request(
                method=request.method,
                url=target_url,
                headers=headers,
                content=body if body else None,
            )
            resp = await client.send(req, stream=True)
        except httpx.HTTPError as exc:
            return JSONResponse(
                status_code=502,
                content={"detail": f"{service} service unreachable ({exc})"},
            )

        resp_headers = {k: v for k, v in resp.headers.items() if k.lower() not in _HOP_BY_HOP}

        async def _iter_stream():
            try:
                async for chunk in resp.aiter_raw():
                    yield chunk
            finally:
                await resp.aclose()

        return StreamingResponse(
            _iter_stream(),
            status_code=resp.status_code,
            headers=resp_headers,
            media_type=resp.headers.get("content-type"),
        )

    async def _proxy_websocket(websocket: WebSocket, service: str, upstream_path: str):
        base = service_targets.get(service)
        if not base:
            await websocket.close(code=1008)
            return
        ws_base = base.replace("http://", "ws://", 1).replace("https://", "wss://", 1)
        target_url = f"{ws_base}/{upstream_path.lstrip('/')}"
        if websocket.url.query:
            target_url = f"{target_url}?{websocket.url.query}"

        await websocket.accept()
        try:
            async with websockets.connect(target_url, max_size=None) as upstream:
                async def _client_to_upstream():
                    try:
                        while True:
                            msg = await websocket.receive()
                            msg_type = msg.get("type")
                            if msg_type == "websocket.disconnect":
                                break
                            if msg.get("text") is not None:
                                await upstream.send(msg["text"])
                            elif msg.get("bytes") is not None:
                                await upstream.send(msg["bytes"])
                    except WebSocketDisconnect:
                        pass
                    except Exception:
                        pass

                async def _upstream_to_client():
                    try:
                        async for data in upstream:
                            if isinstance(data, bytes):
                                await websocket.send_bytes(data)
                            else:
                                await websocket.send_text(str(data))
                    except Exception:
                        pass

                t1 = asyncio.create_task(_client_to_upstream())
                t2 = asyncio.create_task(_upstream_to_client())
                done, pending = await asyncio.wait({t1, t2}, return_when=asyncio.FIRST_COMPLETED)
                for p in pending:
                    p.cancel()
                for d in done:
                    _ = d.exception()
        except Exception:
            try:
                await websocket.close(code=1011)
            except Exception:
                pass

    # Unified single-port service proxies: /proxy/{service}/api/... and /proxy/{service}/ws/...
    @gateway.api_route(
        "/proxy/{service}/{subpath:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    )
    async def proxy_service_http(request: Request, service: str, subpath: str):
        return await _proxy_http(request, service, subpath)

    @gateway.websocket("/proxy/{service}/{subpath:path}")
    async def proxy_service_ws(websocket: WebSocket, service: str, subpath: str):
        await _proxy_websocket(websocket, service, subpath)

    # Nginx-compatible shortcuts (/api/{bot,agent,videology}/... and /ws/...)
    @gateway.api_route(
        "/api/bot/{subpath:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    )
    async def compat_bot_http(request: Request, subpath: str):
        return await _proxy_http(request, "bot", f"api/{subpath}")

    @gateway.api_route(
        "/api/agent/{subpath:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    )
    async def compat_agent_http(request: Request, subpath: str):
        return await _proxy_http(request, "agent", f"api/{subpath}")

    @gateway.api_route(
        "/api/videology/{subpath:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    )
    async def compat_videology_http(request: Request, subpath: str):
        return await _proxy_http(request, "videology", f"api/{subpath}")

    @gateway.websocket("/ws/{subpath:path}")
    async def compat_bot_ws(websocket: WebSocket, subpath: str):
        await _proxy_websocket(websocket, "bot", f"ws/{subpath}")

    # Static Web mounts matching Nginx layout
    if soundboard_dir.is_dir():
        gateway.mount("/modules/soundboard", StaticFiles(directory=str(soundboard_dir), html=True), name="mod_soundboard")
    if bot_web_dir.is_dir():
        gateway.mount("/modules/bot/web", StaticFiles(directory=str(bot_web_dir), html=True), name="mod_bot_web")
    if agent_web_dir.is_dir():
        gateway.mount("/modules/agent/web", StaticFiles(directory=str(agent_web_dir), html=True), name="mod_agent_web")
    if videology_web_dir.is_dir():
        gateway.mount("/modules/videology/web", StaticFiles(directory=str(videology_web_dir), html=True), name="mod_videology_web")

    if web_dir.is_dir():
        @gateway.get("/")
        async def shell_index():
            return FileResponse(str(web_dir / "index.html"))

        gateway.mount("/", StaticFiles(directory=str(web_dir), html=True), name="shell_static")

    return gateway
