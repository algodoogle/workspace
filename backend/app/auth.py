"""Single-user auth: a Bearer token (REST + MCP) or a signed session cookie (web UI)."""
import hashlib
import hmac

from fastapi import HTTPException, Request, status

from .config import get_settings

COOKIE = "ws_session"


def _session_value(token: str) -> str:
    return hmac.new(token.encode(), b"workspace-session-v1", hashlib.sha256).hexdigest()


def token_ok(candidate: str | None) -> bool:
    token = get_settings().workspace_token
    return bool(token and candidate and hmac.compare_digest(candidate.encode(), token.encode()))


def bearer_from_header(value: str | None) -> str | None:
    if value and value.lower().startswith("bearer "):
        return value[7:].strip()
    return None


def is_authenticated(headers_auth: str | None, cookie: str | None) -> bool:
    token = get_settings().workspace_token
    if not token:
        return False
    if token_ok(bearer_from_header(headers_auth)):
        return True
    return bool(cookie and hmac.compare_digest(cookie, _session_value(token)))


def require_auth(request: Request) -> None:
    if not is_authenticated(request.headers.get("authorization"), request.cookies.get(COOKIE)):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "unauthorized", headers={"WWW-Authenticate": "Bearer"})


def session_cookie_value() -> str:
    return _session_value(get_settings().workspace_token)
