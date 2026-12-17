from datetime import datetime, timezone
from email.message import EmailMessage

import pytest

from app.mail.imap_reader import Message, ReadOnlyIMAP, ReadOnlyViolation, check_fetch_items
from app.mail.parser import classify


class FakeIMAP:
    """Records every call so tests can prove nothing but reads happen."""

    def __init__(self, messages: dict[int, bytes], seen: set[int] | None = None):
        self.messages = messages
        self.seen = set(messages) if seen is None else seen  # read by default
        self.calls: list[tuple] = []
        self.untagged_responses = {}

    def login(self, user, password):
        self.calls.append(("login", user))
        return "OK", [b"logged in"]

    def select(self, mailbox, readonly=False):
        self.calls.append(("select", mailbox, readonly))
        self.untagged_responses = {"UIDVALIDITY": [b"42"]}
        return "OK", [str(len(self.messages)).encode()]

    def uid(self, command, *args):
        self.calls.append(("uid", command, *args))
        if command == "SEARCH":
            uids = [u for u in self.messages if "UNSEEN" not in args or u not in self.seen]
            return "OK", [" ".join(str(u) for u in uids).encode()]
        if command == "FETCH":
            uid = int(args[0])
            flags = "\\Seen" if uid in self.seen else ""
            return "OK", [(f"{uid} (UID {uid} FLAGS ({flags}) BODY[] {{n}}".encode(), self.messages[uid]), b")"]
        raise AssertionError(f"unexpected uid command {command}")

    def store(self, *a):
        raise AssertionError("STORE reached the server")

    def logout(self):
        self.calls.append(("logout",))
        return "BYE", []


def raw_email(subject, body, sender="Jane <jane@acme.io>", msgid="<a@x>"):
    m = EmailMessage()
    m["Subject"] = subject
    m["From"] = sender
    m["Message-ID"] = msgid
    m["Date"] = "Wed, 16 Dec 2026 10:00:00 +0000"
    m.set_content(body)
    return m.as_bytes()


@pytest.mark.parametrize("op", ["store", "copy", "move", "expunge", "append", "delete", "select", "close", "uid"])
def test_write_operations_refused(op):
    client = ReadOnlyIMAP(FakeIMAP({}))
    with pytest.raises(ReadOnlyViolation):
        getattr(client, op)


@pytest.mark.parametrize("items", ["(RFC822)", "(BODY[])", "(BODY[TEXT])", "RFC822.TEXT", "(FLAGS BODY[HEADER])"])
def test_fetch_that_marks_read_is_refused(items):
    with pytest.raises(ReadOnlyViolation):
        check_fetch_items(items)


@pytest.mark.parametrize("items", ["(BODY.PEEK[])", "(UID BODY.PEEK[HEADER] RFC822.SIZE)"])
def test_peek_fetch_allowed(items):
    check_fetch_items(items)


def test_fetch_before_examine_refused():
    client = ReadOnlyIMAP(FakeIMAP({}))
    with pytest.raises(ReadOnlyViolation):
        client.uid_fetch("1", "(BODY.PEEK[])")


def test_scan_is_read_only_and_dedupes(session):
    from app.mail.scan import scan_inbox
    from app.models import TriageItem

    fake = FakeIMAP({
        1: raw_email("Interview invitation - Backend Developer at Acme", "Are you free on 22 December at 2pm?", msgid="<1@x>"),
        2: raw_email("Weekly digest", "Some news. Unsubscribe here", sender="news@site.com", msgid="<2@x>"),
        3: raw_email("Rent payment due", "Your rent of 900 is due on 1 January 2027", sender="landlord@lets.co.uk", msgid="<3@x>"),
    })
    result = scan_inbox(session, client=ReadOnlyIMAP(fake))
    assert result["scanned"] == 3 and result["staged"] == 2
    # Mailbox opened read-only, bodies only peeked, nothing else sent.
    assert ("select", "INBOX", True) in fake.calls
    for call in fake.calls:
        assert call[0] in ("login", "select", "uid", "logout")
        if call[0] == "uid":
            assert call[1] in ("SEARCH", "FETCH")
            if call[1] == "FETCH":
                assert "PEEK" in call[3]
    assert set(result["imap_commands"]) <= {"EXAMINE", "UID SEARCH", "UID FETCH", "LOGOUT"}

    items = session.query(TriageItem).all()
    assert {i.proposed_type for i in items} == {"job_task", "life_task"}
    interview = next(i for i in items if i.proposed_type == "job_task")
    assert interview.payload["due_at"].endswith("14:00:00")

    # Second scan: the cursor and Message-ID dedupe stop repeats.
    again = scan_inbox(session, client=ReadOnlyIMAP(fake))
    assert again["staged"] == 0
    assert session.query(TriageItem).count() == 2


def test_unread_recheck_searches_unseen_and_keeps_cursor(session):
    from app.mail.scan import _state, scan_inbox
    from app.models import TriageItem

    fake = FakeIMAP({5: raw_email("Rent payment due", "Your rent of 900 is due on 1 January 2027", msgid="<5@x>")}, seen=set())
    scan_inbox(session, client=ReadOnlyIMAP(fake))
    cursor = _state(session)["last_uid"]
    session.query(TriageItem).delete()  # pretend the item was never staged
    session.commit()

    # A normal check trusts the cursor and finds nothing; a recheck ignores it.
    assert scan_inbox(session, client=ReadOnlyIMAP(fake))["scanned"] == 0
    fake.calls.clear()
    res = scan_inbox(session, client=ReadOnlyIMAP(fake), unread=True)
    assert res["scanned"] == 1 and res["staged"] == 1 and res["unread"] is True
    assert ("uid", "SEARCH", None, "UNSEEN") in fake.calls
    assert _state(session)["last_uid"] == cursor
    # A second recheck looks at the same email again: no new row, the suggestion is refreshed.
    again = scan_inbox(session, client=ReadOnlyIMAP(fake), unread=True)
    assert again["staged"] == 0 and again["rechecked"] == 1
    assert session.query(TriageItem).count() == 1


def test_unread_recheck_brings_back_emails_seen_before(session):
    """Recheck unread looks at every unread email again; only approved ones are left alone."""
    from app.mail.scan import scan_inbox
    from app.models import TriageItem
    from app.services import triage

    fake = FakeIMAP({
        1: raw_email("Rent payment due", "Your rent of 900 is due on 1 January 2027", msgid="<r1@x>"),
        2: raw_email("Hello", "Just saying hi", msgid="<r2@x>"),
        3: raw_email("Another hello", "Also hi", msgid="<r3@x>"),
    }, seen=set())
    assert scan_inbox(session, client=ReadOnlyIMAP(fake))["staged"] == 3
    rent, hello, other = (session.query(TriageItem).filter_by(source_ref=r).one() for r in ("<r1@x>", "<r2@x>", "<r3@x>"))
    triage.discard(session, hello)
    task = triage.approve(session, other)
    session.commit()

    # A normal check still skips everything it has seen.
    assert scan_inbox(session, client=ReadOnlyIMAP(fake))["staged"] == 0

    res = scan_inbox(session, client=ReadOnlyIMAP(fake), unread=True)
    assert res["scanned"] == 3 and res["staged"] == 0 and res["rechecked"] == 2
    session.refresh(rent), session.refresh(hello), session.refresh(other)
    assert rent.status == "pending" and rent.payload["title"].startswith("Pay:")
    assert hello.status == "pending" and hello.reason == "Unread email"
    assert other.status == "approved" and other.resolved_id == task.id
    assert session.query(TriageItem).count() == 3


def _msg(subject, text, sender="x@y.com"):
    return Message(uid=1, message_id="<m>", subject=subject, sender=sender,
                   date=datetime(2026, 12, 16, tzinfo=timezone.utc), text=text)


def test_classifier_rules():
    assert classify(_msg("Thank you for applying to Initech", "We received your application.")).proposed_type == "job"
    rej = classify(_msg("Your application", "Unfortunately we will not be moving forward with your application."))
    assert rej.payload["title"].startswith("Close application")
    appt = classify(_msg("Appointment confirmation", "Your appointment is on 5 January at 09:30"))
    assert appt.payload["tags"] == ["appointment"] and appt.payload["due_at"] == "2027-01-05T09:30:00"
    assert classify(_msg("Hello", "Just saying hi")) is None


def test_unread_emails_are_always_suggested_without_claude(session):
    """No API key: unread mail still lands in the feed (rules first, then a plain fallback)."""
    from app.mail.scan import scan_inbox
    from app.models import TriageItem

    fake = FakeIMAP({
        1: raw_email("5 new jobs for Data Analyst in London", "Data Analyst - Acme - London\nUnsubscribe",
                     sender="Indeed <alert@indeed.com>", msgid="<j1@x>"),
        2: raw_email("Jobs you might like", "Backend Developer at Initech\nUnsubscribe",
                     sender="Totaljobs <jobs@totaljobs.com>", msgid="<j2@x>"),
        3: raw_email("Weekly digest", "Some news. Unsubscribe here", sender="news@site.com", msgid="<n@x>"),
        4: raw_email("Old digest", "Already read. Unsubscribe", sender="news@site.com", msgid="<r@x>"),
    }, seen={4})
    res = scan_inbox(session, client=ReadOnlyIMAP(fake))
    assert res["scanned"] == 4 and res["staged"] == 3 and res["claude_reviewed"] == 0
    items = {i.source_ref: i for i in session.query(TriageItem).all()}
    assert items["<j1@x>"].proposed_type == "job_task" and items["<j2@x>"].proposed_type == "job_task"
    assert items["<n@x>"].payload["title"] == "Check email: Weekly digest"
    assert "<r@x>" not in items  # read and no rule matched
    # FLAGS are peeked alongside the body; nothing marks mail read.
    assert all("PEEK" in c[3] for c in fake.calls if c[:2] == ("uid", "FETCH"))


class FakeClaude:
    """Stands in for anthropic.Anthropic(): messages.parse returns a fixed suggestion."""

    def __init__(self, fail_on: str = ""):
        self.fail_on = fail_on
        self.prompts: list[str] = []
        self.messages = self

    def parse(self, *, model, max_tokens, system, output_config, messages, output_format):
        import anthropic
        import httpx2

        prompt = messages[0]["content"]
        self.prompts.append(prompt)
        if self.fail_on and self.fail_on in prompt:
            req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
            raise anthropic.AuthenticationError("bad key", response=httpx2.Response(401, request=req), body=None)
        out = output_format(
            type="job_task", title="Review 2 Indeed job alerts: Data Analyst at Acme, BI Analyst at Initech",
            role="", description_md="- Data Analyst, Acme\n- BI Analyst, Initech", priority="high",
            due_at="2026-12-20", url="https://indeed.com/j/1", tags=["Job", "alert"],
            reason="Indeed job alert, 2 roles", actionable=True,
        )

        class R:
            stop_reason = "end_turn"
            parsed_output = out
        return R()


@pytest.fixture()
def claude_on(monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_claude_reviews_each_unread_email(session, claude_on):
    from app.mail.scan import scan_inbox
    from app.models import TriageItem

    fake = FakeIMAP({
        1: raw_email("2 new jobs for you", "Data Analyst at Acme...", sender="alert@indeed.com", msgid="<c1@x>"),
        2: raw_email("Hello", "Read already", msgid="<c2@x>"),
    }, seen={2})
    claude = FakeClaude()
    res = scan_inbox(session, client=ReadOnlyIMAP(fake), claude_client=claude)
    assert res["claude_reviewed"] == 1 and res["staged"] == 1
    assert len(claude.prompts) == 1 and "<email>" in claude.prompts[0] and "2 new jobs for you" in claude.prompts[0]
    item = session.query(TriageItem).one()
    assert item.proposed_type == "job_task" and item.reason.startswith("Claude:")
    assert item.payload["title"].startswith("Review 2 Indeed job alerts")
    assert item.payload["due_at"] == "2026-12-20T00:00:00" and item.payload["tags"] == ["job", "alert"]

    # A recheck reviews the unread email again (read mail is never sent) and replaces the suggestion.
    res = scan_inbox(session, client=ReadOnlyIMAP(fake), unread=True, claude_client=claude)
    assert res["rechecked"] == 1 and res["staged"] == 0
    assert len(claude.prompts) == 2 and "2 new jobs for you" in claude.prompts[1]
    assert session.query(TriageItem).count() == 1


def test_claude_failure_falls_back_to_rules(session, claude_on):
    from app.mail.scan import scan_inbox
    from app.models import TriageItem

    fake = FakeIMAP({1: raw_email("Rent payment due", "Your rent of 900 is due on 1 January 2027", msgid="<f@x>")}, seen=set())
    res = scan_inbox(session, client=ReadOnlyIMAP(fake), claude_client=FakeClaude(fail_on="Rent"))
    assert res["staged"] == 1 and res["claude_failed"] == 1 and "API key" in res["claude_error"]
    assert session.query(TriageItem).one().payload["title"].startswith("Pay:")


def test_classifier_catches_job_alerts():
    p = classify(_msg("New jobs matching Python Developer", "Python Developer - Acme\nUnsubscribe",
                      sender="Totaljobs <alerts@totaljobs.com>"))
    assert p is not None and p.proposed_type == "job_task" and "alert" in p.payload["tags"]
