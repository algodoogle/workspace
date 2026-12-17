import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from mcp.server.transport_security import TransportSecuritySettings
from starlette.types import ASGIApp, Receive, Scope, Send

from .api.routes import api, public
from .auth import is_authenticated
from .config import get_settings
from .events import broadcaster
from .mcp_server import mcp
from .services.common import Conflict, Invalid, NotFound
from .services.views import dump



def build_mcp_app() -> ASGIApp:
    """A fresh MCP ASGI app (its session manager can only run once, so one per app startup).

    Bearer auth guards /mcp, so the SDK's localhost-only Host check is turned off
    to allow access over Tailscale / reverse proxy hostnames.
    """
    return mcp.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )


_mcp: dict[str, ASGIApp] = {}


class McpGate:
    """Send /mcp to the MCP app, only with a valid Bearer token."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and (scope["path"] == "/mcp" or scope["path"].startswith("/mcp/")):
            headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
            if not is_authenticated(headers.get("authorization"), None):
                resp = JSONResponse({"detail": "unauthorized"}, status_code=401, headers={"WWW-Authenticate": "Bearer"})
                await resp(scope, receive, send)
                return
            if scope["path"] == "/mcp/":
                scope = dict(scope, path="/mcp")
            mcp_app = _mcp.get("app")
            if mcp_app is None:
                await JSONResponse({"detail": "starting"}, status_code=503)(scope, receive, send)
                return
            await mcp_app(scope, receive, send)
            return
        await self.app(scope, receive, send)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    broadcaster.bind_loop(asyncio.get_running_loop())
    _mcp["app"] = build_mcp_app()
    try:
        async with mcp.session_manager.run():
            yield
    finally:
        _mcp.pop("app", None)


def create_app() -> FastAPI:
    app = FastAPI(title="Workspace", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.include_router(public)
    app.include_router(api)

    @app.exception_handler(NotFound)
    async def _nf(_r: Request, e: NotFound):
        return JSONResponse({"detail": str(e)}, status_code=404)

    @app.exception_handler(Invalid)
    async def _inv(_r: Request, e: Invalid):
        return JSONResponse({"detail": str(e)}, status_code=422)

    @app.exception_handler(Conflict)
    async def _conf(_r: Request, e: Conflict):
        return JSONResponse({"detail": "version conflict", "current": dump(e.current)}, status_code=409)

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    frontend: Path = get_settings().frontend_dir
    if frontend.is_dir():
        root = frontend.resolve()

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse({"detail": "not found"}, status_code=404)
            target = (root / path).resolve()
            if path and target.is_file() and root in target.parents:
                headers = {"Cache-Control": "no-cache"} if target.name in ("sw.js", "service-worker.js", "manifest.webmanifest") else None
                return FileResponse(target, headers=headers)
            for fallback in ("200.html", "index.html"):
                if (root / fallback).is_file():
                    return FileResponse(root / fallback, headers={"Cache-Control": "no-cache"})
            return JSONResponse({"detail": "not found"}, status_code=404)

    return app


app = McpGate(create_app())
