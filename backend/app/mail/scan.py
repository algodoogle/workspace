"""On-demand inbox scan. Runs only when the user presses Refresh / Recheck unread or runs the CLI.

Two modes: the default checks for mail newer than the last scan (a cursor); `unread=True`
rechecks every unread inbox message, ignoring the cursor and the day window. Message-ID dedupe
in the triage queue stops either from staging the same email twice. A recheck leaves the
cursor alone, so it can't make the next normal check skip a read message."""
import json
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Meta, TriageItem
from ..services import triage
from ..services.common import local_now, local_today
from . import gmail_api
from .imap_reader import ReadOnlyIMAP, connect, fetch_messages
from .parser import classify

STATE_KEY = "inbox_scan"


class ScanError(Exception):
    pass


def _state(db: Session) -> dict[str, Any]:
    row = db.get(Meta, STATE_KEY)
    return json.loads(row.value) if row and row.value else {}


def _save_state(db: Session, state: dict[str, Any]) -> None:
    row = db.get(Meta, STATE_KEY)
    if row is None:
        db.add(Meta(key=STATE_KEY, value=json.dumps(state)))
    else:
        row.value = json.dumps(state)


def scan_status(db: Session) -> dict[str, Any]:
    st = get_settings()
    g = gmail_api.status()
    provider = "gmail" if g["gmail_connected"] else "imap" if st.imap_configured else None
    pending = db.scalar(
        select(func.count()).select_from(TriageItem).where(
            TriageItem.status == "pending", TriageItem.deleted_at.is_(None)
        )
    )
    mailbox = g["gmail_email"] if provider == "gmail" else st.imap_mailbox
    return {"configured": provider is not None, "provider": provider, "mailbox": mailbox, "pending": pending, **g, **_state(db)}


def _stage(db: Session, msg) -> bool:
    proposal = classify(msg)
    if proposal is None:
        return False
    item = triage.stage(
        db,
        source="email",
        source_ref=msg.message_id,
        proposed_type=proposal.proposed_type,
        payload=proposal.payload,
        reason=proposal.reason,
        snippet=f"{msg.sender}\n{msg.subject}\n\n{msg.text[:1500]}",
        received_at=msg.date.replace(tzinfo=None) if msg.date else None,
    )
    return item is not None


def scan_gmail(db: Session, reader: gmail_api.GmailReader | None = None, unread: bool = False) -> dict[str, Any]:
    """Read-only scan over the Gmail API (gmail.readonly). Message-ID dedupe stops repeats."""
    st = get_settings()
    if reader is None:
        tok = gmail_api.load_token()
        if not tok:
            raise ScanError("Gmail is not connected. Connect it in Settings.")
        reader = gmail_api.GmailReader(tok)
    state = _state(db)
    since = local_today() - timedelta(days=st.scan_max_days)
    after_ms = int(state.get("gmail_after_ms", 0))
    seen = staged = 0
    newest = after_ms
    try:
        for msg in reader.fetch_messages(since, after_ms, st.scan_max_messages, unread_only=unread):
            seen += 1
            newest = max(newest, msg.uid)
            staged += _stage(db, msg)
    except gmail_api.GmailError as e:
        raise ScanError(str(e)) from e
    state.update(last_scan_at=local_now().isoformat(timespec="seconds"), last_seen=seen, last_staged=staged)
    if not unread:
        state["gmail_after_ms"] = newest
    _save_state(db, state)
    db.commit()
    return {"scanned": seen, "staged": staged, "provider": "gmail", "unread": unread, "requests": reader.log}


def scan_inbox(db: Session, client: ReadOnlyIMAP | None = None, unread: bool = False) -> dict[str, Any]:
    st = get_settings()
    if client is None and gmail_api.connected():
        return scan_gmail(db, unread=unread)
    if client is None:
        if not st.imap_configured:
            raise ScanError("Email is not connected. Connect Gmail in Settings.")
        try:
            client = connect(st.imap_host, st.imap_port, st.imap_user, st.imap_password)
        except Exception as e:  # noqa: BLE001
            raise ScanError(f"Could not connect to {st.imap_host}: {e}") from e

    state = _state(db)
    since = local_today() - timedelta(days=st.scan_max_days)
    seen = staged = 0
    max_seen = 0
    try:
        for msg in fetch_messages(
            client, st.imap_mailbox, since, int(state.get("last_uid", 0)), st.scan_max_messages,
            uidvalidity=state.get("uidvalidity"), unread_only=unread,
        ):
            seen += 1
            max_seen = max(max_seen, msg.uid)
            staged += _stage(db, msg)
        state.update(last_scan_at=local_now().isoformat(timespec="seconds"), last_seen=seen, last_staged=staged)
        if not unread:  # a recheck leaves the cursor where it was
            old_validity = state.get("uidvalidity")
            if old_validity and client.uidvalidity and old_validity != client.uidvalidity:
                max_uid = max_seen  # mailbox UIDs were renumbered; start the cursor again
            else:
                max_uid = max(int(state.get("last_uid", 0)), max_seen)
            state.update(last_uid=max_uid, uidvalidity=client.uidvalidity)
        _save_state(db, state)
        db.commit()
    finally:
        client.logout()
    return {"scanned": seen, "staged": staged, "unread": unread, "imap_commands": client.log}
