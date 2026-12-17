"""Gmail over OAuth: read-only scope, read-only requests, state/PKCE, dedupe."""
import base64
import json
import urllib.parse

import pytest

from app.mail import gmail_api
from tests.test_mail import raw_email

READONLY = gmail_api.SCOPE


@pytest.fixture()
def gmail_env(monkeypatch, tmp_path):
    from app.config import get_settings

    monkeypatch.setenv("GMAIL_CLIENT_ID", "cid")
    monkeypatch.setenv("GMAIL_CLIENT_SECRET", "secret")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


class FakeGoogle:
    """Answers token, profile, list and get. Records every request."""

    def __init__(self, messages: dict[str, tuple[int, bytes]], scope: str = READONLY, unread: set[str] = frozenset()):
        self.messages = messages
        self.unread = unread  # id -> (internalDate ms, raw rfc822)
        self.scope = scope
        self.calls: list[tuple[str, str]] = []
        self.queries: list[str] = []

    def __call__(self, method, url, form, headers):
        self.calls.append((method, url))
        u = urllib.parse.urlparse(url)
        if url == gmail_api.TOKEN_URL:
            body = {"access_token": "at", "expires_in": 3600, "scope": self.scope}
            if form.get("grant_type") == "authorization_code":
                assert form["code_verifier"] and form["code"] == "good"
                body["refresh_token"] = "rt"
            return 200, json.dumps(body).encode()
        if url == gmail_api.REVOKE_URL:
            return 200, b""
        assert method == "GET" and headers["Authorization"] == "Bearer at"
        if u.path.endswith("/profile"):
            return 200, json.dumps({"emailAddress": "me@gmail.com"}).encode()
        if u.path.endswith("/messages"):
            q = urllib.parse.parse_qs(u.query)["q"][0]
            self.queries.append(q)
            assert q.startswith("in:inbox after:") or q == "in:inbox is:unread"
            return 200, json.dumps({"messages": [{"id": i} for i in sorted(self.messages, reverse=True)]}).encode()
        mid = u.path.rsplit("/", 1)[1]
        internal, raw = self.messages[mid]
        labels = ["INBOX"] + (["UNREAD"] if mid in self.unread else [])
        return 200, json.dumps({"id": mid, "labelIds": labels, "internalDate": str(internal), "raw": base64.urlsafe_b64encode(raw).decode()}).encode()


def _connect(fake):
    url = gmail_api.authorization_url("http://localhost:8000/api/gmail/callback")
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert q["scope"] == [READONLY] and q["code_challenge_method"] == ["S256"]
    return gmail_api.finish_authorization(q["state"][0], "good", fake)


def test_connect_stores_token_and_state_is_single_use(gmail_env):
    fake = FakeGoogle({})
    assert _connect(fake) == {"email": "me@gmail.com"}
    assert gmail_api.connected() and gmail_api.load_token()["refresh_token"] == "rt"
    with pytest.raises(gmail_api.GmailError):
        gmail_api.finish_authorization("made-up-state", "good", fake)


def test_refuses_token_with_write_scope(gmail_env):
    fake = FakeGoogle({}, scope=f"{READONLY} https://mail.google.com/")
    with pytest.raises(gmail_api.GmailError, match="write access"):
        _connect(fake)
    assert not gmail_api.connected()
    gmail_api.check_scopes(READONLY)  # read-only alone is fine
    with pytest.raises(gmail_api.GmailError):
        gmail_api.check_scopes("https://www.googleapis.com/auth/gmail.modify")


def test_reader_only_allows_read_endpoints(gmail_env):
    reader = gmail_api.GmailReader({"refresh_token": "rt"}, FakeGoogle({}))
    for path in ("/messages/abc/modify", "/messages/send", "/messages/batchDelete", "/drafts"):
        with pytest.raises(gmail_api.ReadOnlyViolation):
            reader._get(path)


def test_scan_over_gmail_stages_and_dedupes(gmail_env, session):
    from app.mail.scan import scan_gmail
    from app.models import TriageItem

    msgs = {
        "a1": (1_797_000_000_000, raw_email("Interview invitation: Initech", "Can you do Tuesday 22 December at 2pm?", msgid="<i@x>")),
        "a2": (1_797_000_100_000, raw_email("Your weekly newsletter", "Nothing to do here.", msgid="<n@x>")),
    }
    fake = FakeGoogle(msgs)
    res = scan_gmail(session, gmail_api.GmailReader({"refresh_token": "rt"}, fake))
    assert res["scanned"] == 2 and res["staged"] == 1
    assert all(m == "GET" for m, u in fake.calls if u.startswith(gmail_api.API))

    again = scan_gmail(session, gmail_api.GmailReader({"refresh_token": "rt"}, fake))
    assert again["staged"] == 0  # cursor + Message-ID dedupe
    assert session.query(TriageItem).count() == 1


def test_gmail_unread_recheck_ignores_cursor(gmail_env, session):
    from app.mail.scan import _state, scan_gmail
    from app.models import TriageItem

    msgs = {"b1": (1_797_000_000_000, raw_email("Rent payment due", "Your rent of 900 is due on 1 January 2027", msgid="<r@x>"))}
    fake = FakeGoogle(msgs)
    scan_gmail(session, gmail_api.GmailReader({"refresh_token": "rt"}, fake))
    cursor = _state(session)["gmail_after_ms"]
    session.query(TriageItem).delete()
    session.commit()

    assert scan_gmail(session, gmail_api.GmailReader({"refresh_token": "rt"}, fake))["scanned"] == 0
    res = scan_gmail(session, gmail_api.GmailReader({"refresh_token": "rt"}, fake), unread=True)
    assert res["scanned"] == 1 and res["staged"] == 1
    assert fake.queries[-1] == "in:inbox is:unread"
    assert _state(session)["gmail_after_ms"] == cursor


def test_disconnect_revokes_and_deletes(gmail_env):
    fake = FakeGoogle({})
    _connect(fake)
    gmail_api.disconnect(fake)
    assert not gmail_api.connected()
    assert (gmail_env / "gmail_token.json").exists() is False
    assert any(u == gmail_api.REVOKE_URL for _, u in fake.calls)


def test_system_update_needs_config(client):
    assert client.get("/api/system").json()["updater_configured"] is False
    assert client.post("/api/system/update").status_code == 400


def test_gmail_unread_label_makes_every_unread_email_a_suggestion(gmail_env, session):
    from app.mail.scan import scan_gmail
    from app.models import TriageItem

    msgs = {
        "c1": (1_797_000_000_000, raw_email("Your weekly newsletter", "Nothing much. Unsubscribe", msgid="<u@x>")),
        "c2": (1_797_000_100_000, raw_email("Another newsletter", "Already read. Unsubscribe", msgid="<v@x>")),
    }
    res = scan_gmail(session, gmail_api.GmailReader({"refresh_token": "rt"}, FakeGoogle(msgs, unread={"c1"})))
    assert res["scanned"] == 2 and res["staged"] == 1
    assert session.query(TriageItem).one().source_ref == "<u@x>"
