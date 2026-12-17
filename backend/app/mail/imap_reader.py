"""A read-only IMAP client.

Safety is enforced here in code:
- The mailbox is opened with EXAMINE (select readonly=True), so the server itself
  refuses changes for the session.
- Message bodies are fetched with BODY.PEEK[...], which never sets \\Seen.
- Every command goes through an allow-list. STORE, COPY, MOVE, EXPUNGE, APPEND,
  DELETE, plain SELECT, or a FETCH of a non-PEEK body raise ReadOnlyViolation
  before anything is sent.
"""
import email
import email.policy
import imaplib
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from email.message import EmailMessage
from email.utils import parsedate_to_datetime


class ReadOnlyViolation(RuntimeError):
    pass


ALLOWED_COMMANDS = {"LOGIN", "CAPABILITY", "EXAMINE", "SEARCH", "UID SEARCH", "FETCH", "UID FETCH", "LOGOUT", "NOOP"}
_BODY_ITEM = re.compile(r"\b(RFC822(\.TEXT)?|BODY\[)", re.IGNORECASE)


def check_fetch_items(items: str) -> None:
    """FETCH may only read bodies via BODY.PEEK[...] (never RFC822 or BODY[...])."""
    cleaned = re.sub(r"BODY\.PEEK\[", "", items, flags=re.IGNORECASE)
    cleaned = re.sub(r"RFC822\.(SIZE|HEADER)", "", cleaned, flags=re.IGNORECASE)
    if _BODY_ITEM.search(cleaned):
        raise ReadOnlyViolation(f"FETCH items would mark messages read: {items!r}")


class ReadOnlyIMAP:
    """Wraps an imaplib.IMAP4 (or a fake with the same methods) and exposes only reads."""

    def __init__(self, conn) -> None:
        self._conn = conn
        self.log: list[str] = []
        self._examined = False
        self.uidvalidity: str | None = None

    def _allow(self, command: str) -> None:
        if command not in ALLOWED_COMMANDS:
            raise ReadOnlyViolation(f"IMAP command not allowed: {command}")
        self.log.append(command)

    # --- allowed operations ---------------------------------------------------
    def login(self, user: str, password: str):
        self._allow("LOGIN")
        return self._conn.login(user, password)

    def examine(self, mailbox: str = "INBOX"):
        self._allow("EXAMINE")
        typ, data = self._conn.select(mailbox, readonly=True)
        if typ != "OK":
            raise RuntimeError(f"could not open {mailbox}: {data!r}")
        self._examined = True
        self.uidvalidity = None
        untagged = getattr(self._conn, "untagged_responses", {}) or {}
        vals = untagged.get("UIDVALIDITY")
        if vals:
            raw = vals[-1]
            self.uidvalidity = raw.decode() if isinstance(raw, bytes) else str(raw)
        return typ, data

    def uid_search(self, *criteria: str):
        self._require_examined()
        self._allow("UID SEARCH")
        return self._conn.uid("SEARCH", None, *criteria)

    def uid_fetch(self, uids: str, items: str):
        self._require_examined()
        self._allow("UID FETCH")
        check_fetch_items(items)
        return self._conn.uid("FETCH", uids, items)

    def logout(self):
        self._allow("LOGOUT")
        try:
            return self._conn.logout()
        except Exception:  # noqa: BLE001 - logout failures don't matter
            return None

    def _require_examined(self) -> None:
        if not self._examined:
            raise ReadOnlyViolation("mailbox must be opened read-only with examine() first")

    # --- everything else is refused ---------------------------------------------
    def __getattr__(self, name: str):
        raise ReadOnlyViolation(f"IMAP operation not allowed: {name}")


@dataclass
class Message:
    uid: int
    message_id: str
    subject: str
    sender: str
    date: datetime | None
    text: str
    unread: bool = False


def _body_text(msg: EmailMessage) -> str:
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    try:
        content = part.get_content()
    except (LookupError, KeyError):
        payload = part.get_payload(decode=True) or b""
        content = payload.decode("utf-8", errors="replace")
    if part.get_content_type() == "text/html":
        content = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", content, flags=re.S | re.I)
        content = re.sub(r"<br\s*/?>|</p>|</div>", "\n", content, flags=re.I)
        content = re.sub(r"<[^>]+>", " ", content)
        content = re.sub(r"&nbsp;", " ", content)
        content = re.sub(r"&amp;", "&", content)
    return re.sub(r"[ \t]+", " ", content).strip()


def parse_raw(uid: int, raw: bytes, unread: bool = False) -> Message:
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    try:
        dt = parsedate_to_datetime(msg["Date"]) if msg["Date"] else None
    except (TypeError, ValueError):
        dt = None
    return Message(
        uid=uid,
        message_id=(msg["Message-ID"] or f"<uid-{uid}>").strip(),
        subject=str(msg["Subject"] or ""),
        sender=str(msg["From"] or ""),
        date=dt,
        text=_body_text(msg)[:20000],
        unread=unread,
    )


def fetch_messages(
    client: ReadOnlyIMAP,
    mailbox: str,
    since: date,
    after_uid: int,
    limit: int,
    uidvalidity: str | None = None,
    unread_only: bool = False,
) -> Iterator[Message]:
    """Yield messages since a date. after_uid is only trusted if UIDVALIDITY is unchanged;
    Message-ID dedupe in the triage queue is the real guard against repeats.
    With unread_only, every unread message instead, whatever its age or the cursor."""
    client.examine(mailbox)
    if unread_only or (uidvalidity and client.uidvalidity and uidvalidity != client.uidvalidity):
        after_uid = 0
    criteria = ("UNSEEN",) if unread_only else ("SINCE", since.strftime("%d-%b-%Y"))
    typ, data = client.uid_search(*criteria)
    if typ != "OK" or not data or not data[0]:
        return
    uids = [int(u) for u in data[0].split() if int(u) > after_uid]
    for uid in uids[-limit:]:
        typ, parts = client.uid_fetch(str(uid), "(FLAGS BODY.PEEK[])")
        if typ != "OK":
            continue
        # FLAGS can come before or after the body literal, so look in every non-body piece.
        meta = " ".join(
            (p[0] if isinstance(p, tuple) else p).decode(errors="replace")
            for p in parts if isinstance(p if not isinstance(p, tuple) else p[0], (bytes, bytearray))
        )
        for part in parts:
            if isinstance(part, tuple) and len(part) >= 2 and isinstance(part[1], (bytes, bytearray)):
                yield parse_raw(uid, bytes(part[1]), unread=unread_only or "\\Seen" not in meta)
                break


def connect(host: str, port: int, user: str, password: str) -> ReadOnlyIMAP:
    client = ReadOnlyIMAP(imaplib.IMAP4_SSL(host, port))
    client.login(user, password)
    return client
