from datetime import datetime, timezone
from email.message import EmailMessage

import pytest

from app.mail.imap_reader import Message, ReadOnlyIMAP, ReadOnlyViolation, check_fetch_items
from app.mail.parser import classify


class FakeIMAP:
    """Records every call so tests can prove nothing but reads happen."""

    def __init__(self, messages: dict[int, bytes]):
        self.messages = messages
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
            return "OK", [" ".join(str(u) for u in self.messages).encode()]
        if command == "FETCH":
            uid = int(args[0])
            return "OK", [(f"{uid} (UID {uid} BODY[] {{n}}".encode(), self.messages[uid]), b")"]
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

    fake = FakeIMAP({5: raw_email("Rent payment due", "Your rent of 900 is due on 1 January 2027", msgid="<5@x>")})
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
    # Dedupe still holds on a second recheck.
    assert scan_inbox(session, client=ReadOnlyIMAP(fake), unread=True)["staged"] == 0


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
