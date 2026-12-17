"""Read-only Gmail access over OAuth 2.0 (the Gmail REST API).

Why this is safer than an IMAP app password:
- The app asks Google for one scope only, `gmail.readonly`. With that grant Google itself
  refuses any change (send, delete, label, mark read), whatever the code does.
- If Google ever returns a token with any broader Gmail scope, it is rejected and not stored.
- You can revoke access at any time from the Settings page or from your Google account,
  without changing your Google password.

Read-only is also enforced in code: GmailReader only issues GET requests to an allow-list of
read endpoints (profile, messages.list, messages.get).

The flow: Settings > Connect Gmail -> Google consent screen -> /api/gmail/callback.
The callback is protected by a single-use `state` (10 minutes) and PKCE (S256).
The refresh token is stored in <DATA_DIR>/gmail_token.json and never returned by the API.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from ..config import get_settings
from .imap_reader import Message, parse_raw

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://gmail.googleapis.com/gmail/v1/users/me"

# Any Gmail scope other than read-only means the token could change mail: refuse it.
_WRITE_SCOPES = re.compile(r"https://(mail\.google\.com/|www\.googleapis\.com/auth/gmail\.(?!readonly\b)\w+)")
_ALLOWED_GET = re.compile(r"^/(profile|messages|messages/[0-9a-f]{1,32})$")  # Gmail message ids are hex
STATE_TTL = 600


class GmailError(Exception):
    pass


class ReadOnlyViolation(RuntimeError):
    pass


# (method, url, form-or-None, headers) -> (status, body bytes). Replaced in tests.
Transport = Callable[[str, str, dict[str, str] | None, dict[str, str]], tuple[int, bytes]]


def _http(method: str, url: str, form: dict[str, str] | None, headers: dict[str, str]) -> tuple[int, bytes]:
    data = urllib.parse.urlencode(form).encode() if form is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


# --- configuration and token storage ------------------------------------------------------
def configured() -> bool:
    st = get_settings()
    return bool(st.gmail_client_id and st.gmail_client_secret)


def _token_path() -> Path:
    return get_settings().data_dir / "gmail_token.json"


def load_token() -> dict[str, Any] | None:
    p = _token_path()
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return None


def _save_token(tok: dict[str, Any]) -> None:
    p = _token_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(tok), "utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(p)


def connected() -> bool:
    tok = load_token()
    return bool(configured() and tok and tok.get("refresh_token"))


def status() -> dict[str, Any]:
    tok = load_token() or {}
    return {
        "gmail_available": configured(),
        "gmail_connected": connected(),
        "gmail_email": tok.get("email") if connected() else None,
        "gmail_connected_at": tok.get("connected_at") if connected() else None,
    }


# --- authorization (state + PKCE) -----------------------------------------------------------
_pending: dict[str, tuple[float, str, str]] = {}  # state -> (created, code_verifier, redirect_uri)
_lock = threading.Lock()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def authorization_url(redirect_uri: str) -> str:
    if not configured():
        raise GmailError("Gmail OAuth is not set up. Set GMAIL_CLIENT_ID and GMAIL_CLIENT_SECRET on the server.")
    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(48)
    now = time.time()
    with _lock:
        for k in [k for k, v in _pending.items() if now - v[0] > STATE_TTL]:
            del _pending[k]
        _pending[state] = (now, verifier, redirect_uri)
    params = {
        "client_id": get_settings().gmail_client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",  # always return a refresh token
        "include_granted_scopes": "false",
        "state": state,
        "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()),
        "code_challenge_method": "S256",
    }
    return f"{AUTH_URL}?{urllib.parse.urlencode(params)}"


def check_scopes(scope: str) -> None:
    granted = set(scope.split())
    if SCOPE not in granted:
        raise GmailError("Google did not grant read-only Gmail access.")
    broader = [s for s in granted if _WRITE_SCOPES.match(s)]
    if broader:
        raise GmailError(f"Refusing a token with write access ({', '.join(sorted(broader))}). Only gmail.readonly is allowed.")


def finish_authorization(state: str, code: str, transport: Transport = _http) -> dict[str, Any]:
    with _lock:
        entry = _pending.pop(state, None)
    if entry is None or time.time() - entry[0] > STATE_TTL:
        raise GmailError("This sign-in link has expired or was already used. Start again from Settings.")
    _, verifier, redirect_uri = entry
    st = get_settings()
    code_, body = transport("POST", TOKEN_URL, {
        "code": code,
        "client_id": st.gmail_client_id,
        "client_secret": st.gmail_client_secret,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
        "code_verifier": verifier,
    }, {"Content-Type": "application/x-www-form-urlencoded"})
    data = _json(body)
    if code_ != 200 or "refresh_token" not in data:
        raise GmailError(f"Google refused the sign-in: {data.get('error_description') or data.get('error') or code_}")
    check_scopes(data.get("scope", ""))
    tok = {
        "refresh_token": data["refresh_token"],
        "scope": data.get("scope", ""),
        "connected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    reader = GmailReader(tok, transport)
    tok["email"] = reader.profile().get("emailAddress")
    _save_token(tok)
    return {"email": tok["email"]}


def disconnect(transport: Transport = _http) -> None:
    tok = load_token()
    if tok and tok.get("refresh_token"):
        transport("POST", REVOKE_URL, {"token": tok["refresh_token"]}, {"Content-Type": "application/x-www-form-urlencoded"})
    try:
        _token_path().unlink()
    except FileNotFoundError:
        pass


def _json(body: bytes) -> dict[str, Any]:
    try:
        return json.loads(body or b"{}")
    except ValueError:
        return {}


# --- reading ---------------------------------------------------------------------------------
@dataclass
class GmailReader:
    token: dict[str, Any]
    transport: Transport = _http
    _access: str | None = None
    _expires: float = 0

    def __post_init__(self) -> None:
        self.log: list[str] = []

    def _access_token(self) -> str:
        if self._access and time.time() < self._expires - 60:
            return self._access
        st = get_settings()
        code, body = self.transport("POST", TOKEN_URL, {
            "client_id": st.gmail_client_id,
            "client_secret": st.gmail_client_secret,
            "refresh_token": self.token["refresh_token"],
            "grant_type": "refresh_token",
        }, {"Content-Type": "application/x-www-form-urlencoded"})
        data = _json(body)
        if code != 200 or "access_token" not in data:
            raise GmailError(f"Could not refresh Gmail access ({data.get('error') or code}). Reconnect Gmail in Settings.")
        if data.get("scope"):
            check_scopes(data["scope"])
        self._access = data["access_token"]
        self._expires = time.time() + int(data.get("expires_in", 3600))
        return self._access

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if not _ALLOWED_GET.match(path):
            raise ReadOnlyViolation(f"Gmail request not allowed: {path}")
        url = API + path + (f"?{urllib.parse.urlencode(params, doseq=True)}" if params else "")
        self.log.append(f"GET {path}")
        code, body = self.transport("GET", url, None, {"Authorization": f"Bearer {self._access_token()}"})
        data = _json(body)
        if code != 200:
            raise GmailError(f"Gmail API error {code}: {data.get('error', {}).get('message', '') if isinstance(data.get('error'), dict) else data}")
        return data

    def profile(self) -> dict[str, Any]:
        return self._get("/profile")

    def fetch_messages(self, since: date, after_ms: int, limit: int, unread_only: bool = False) -> Iterator[Message]:
        """Inbox messages since a date (newest `limit`), oldest first. `uid` is Gmail's internalDate (ms).
        With unread_only, every unread inbox message instead, whatever its age or the cursor."""
        if unread_only:
            query, after_ms = "in:inbox is:unread", 0
        else:
            after = max(int(datetime(since.year, since.month, since.day, tzinfo=timezone.utc).timestamp()), after_ms // 1000)
            query = f"in:inbox after:{after}"
        ids: list[str] = []
        page: str | None = None
        while len(ids) < limit:
            params: dict[str, Any] = {"q": query, "maxResults": min(100, limit - len(ids))}
            if page:
                params["pageToken"] = page
            data = self._get("/messages", params)
            ids += [m["id"] for m in data.get("messages", [])]
            page = data.get("nextPageToken")
            if not page:
                break
        for mid in reversed(ids):  # the API lists newest first
            m = self._get(f"/messages/{mid}", {"format": "raw"})
            internal = int(m.get("internalDate", 0))
            if internal <= after_ms:
                continue
            raw = base64.urlsafe_b64decode(m["raw"] + "=" * (-len(m["raw"]) % 4))
            yield parse_raw(internal, raw, unread=unread_only or "UNREAD" in m.get("labelIds", []))

    def logout(self) -> None:  # same shape as the IMAP client
        self._access = None
