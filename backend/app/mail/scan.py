"""On-demand inbox scan. Runs only when the user presses Refresh / Recheck unread or runs the CLI.

Two modes: the default checks for mail newer than the last scan (a cursor); `unread=True`
rechecks every unread inbox message, ignoring the cursor and the day window. A normal check
skips any email it has staged before (Message-ID dedupe). A recheck looks at every unread email
again, even ones seen earlier: a pending or discarded suggestion is replaced with a fresh one
and put back in the feed as pending. Only emails already approved (they became a task, job,
idea or project) are left alone, so a recheck can't make duplicates. A recheck leaves the cursor
alone, so it can't make the next normal check skip a read message.

Every unread email is treated as a potential task: with ANTHROPIC_API_KEY set, Claude reviews
each one and suggests a task; otherwise (or if a call fails) the rule-based classifier does, and
an unread email no rule matches still gets a plain "Check email" suggestion. Read emails only
go through the rules. Nothing is added until the user approves it in the email feed."""
import json
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Meta, TriageItem
from ..services import triage
from ..services.common import local_now, local_today
from . import claude_review, gmail_api
from .imap_reader import Message, ReadOnlyIMAP, connect, fetch_messages
from .parser import Proposal, classify, fallback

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
    return {"configured": provider is not None, "provider": provider, "mailbox": mailbox, "pending": pending,
            "claude_review": claude_review.enabled(), **g, **_state(db)}


def _existing(db: Session, message_id: str) -> TriageItem | None:
    return db.scalar(
        select(TriageItem).where(TriageItem.source == "email", TriageItem.source_ref == message_id)
    )


def _process(db: Session, msgs: list[Message], claude_client=None, recheck: bool = False) -> dict[str, Any]:
    """Suggest a task for each message (Claude for unread ones when enabled) and stage it.

    Normally an email staged before is skipped. With recheck, an unread email seen before is
    reviewed again and its suggestion replaced, unless it was already approved."""
    fresh: dict[str, Message] = {}
    earlier: dict[str, TriageItem] = {}
    for m in msgs:
        if m.message_id in fresh:
            continue
        row = _existing(db, m.message_id)
        if row is None:
            fresh[m.message_id] = m
        elif recheck and m.unread and row.status != "approved":
            fresh[m.message_id] = m
            earlier[m.message_id] = row
    unread = [m for m in fresh.values() if m.unread]
    reviews = claude_review.review_many(unread, local_today(), claude_client) if unread and claude_review.enabled() else {}
    failures = [r for r in reviews.values() if isinstance(r, claude_review.ReviewError)]
    staged = rechecked = 0
    for m in fresh.values():
        proposal = reviews.get(m.message_id)
        if not isinstance(proposal, Proposal):
            proposal = classify(m) or (fallback(m) if m.unread else None)
        if m.message_id in earlier:
            rechecked += _restage(earlier[m.message_id], m, proposal)
        else:
            staged += _stage(db, m, proposal)
    out: dict[str, Any] = {"staged": staged, "rechecked": rechecked,
                           "claude_reviewed": len(reviews) - len(failures), "claude_failed": len(failures)}
    if failures:
        out["claude_error"] = str(failures[0])
    return out


def _snippet(msg: Message) -> str:
    return f"{msg.sender}\n{msg.subject}\n\n{msg.text[:1500]}"


def _received(msg: Message):
    return msg.date.replace(tzinfo=None) if msg.date else None


def _stage(db: Session, msg: Message, proposal: Proposal | None) -> bool:
    if proposal is None:
        return False
    item = triage.stage(
        db,
        source="email",
        source_ref=msg.message_id,
        proposed_type=proposal.proposed_type,
        payload=proposal.payload,
        reason=proposal.reason,
        snippet=_snippet(msg),
        received_at=_received(msg),
    )
    return item is not None


def _restage(item: TriageItem, msg: Message, proposal: Proposal | None) -> bool:
    """Replace an earlier suggestion for this email and put it back in the feed as pending."""
    if proposal is None:
        return False
    item.proposed_type = proposal.proposed_type
    item.payload = proposal.payload
    item.reason = proposal.reason[:300]
    item.snippet = _snippet(msg)[:4000]
    item.received_at = _received(msg)
    item.status = "pending"
    item.deleted_at = None
    item.resolved_type = None
    item.resolved_id = None
    return True


def scan_gmail(db: Session, reader: gmail_api.GmailReader | None = None, unread: bool = False,
               claude_client=None) -> dict[str, Any]:
    """Read-only scan over the Gmail API (gmail.readonly). Message-ID dedupe stops repeats on a normal check."""
    st = get_settings()
    if reader is None:
        tok = gmail_api.load_token()
        if not tok:
            raise ScanError("Gmail is not connected. Connect it in Settings.")
        reader = gmail_api.GmailReader(tok)
    state = _state(db)
    since = local_today() - timedelta(days=st.scan_max_days)
    after_ms = int(state.get("gmail_after_ms", 0))
    newest = after_ms
    try:
        msgs = list(reader.fetch_messages(since, after_ms, st.scan_max_messages, unread_only=unread))
    except gmail_api.GmailError as e:
        raise ScanError(str(e)) from e
    for msg in msgs:
        newest = max(newest, msg.uid)
    seen = len(msgs)
    result = _process(db, msgs, claude_client, recheck=unread)
    staged = result["staged"]
    state.update(last_scan_at=local_now().isoformat(timespec="seconds"), last_seen=seen, last_staged=staged)
    if not unread:
        state["gmail_after_ms"] = newest
    _save_state(db, state)
    db.commit()
    return {"scanned": seen, **result, "provider": "gmail", "unread": unread, "requests": reader.log}


def scan_inbox(db: Session, client: ReadOnlyIMAP | None = None, unread: bool = False,
               claude_client=None) -> dict[str, Any]:
    st = get_settings()
    if client is None and gmail_api.connected():
        return scan_gmail(db, unread=unread, claude_client=claude_client)
    if client is None:
        if not st.imap_configured:
            raise ScanError("Email is not connected. Connect Gmail in Settings.")
        try:
            client = connect(st.imap_host, st.imap_port, st.imap_user, st.imap_password)
        except Exception as e:  # noqa: BLE001
            raise ScanError(f"Could not connect to {st.imap_host}: {e}") from e

    state = _state(db)
    since = local_today() - timedelta(days=st.scan_max_days)
    try:
        msgs = list(fetch_messages(
            client, st.imap_mailbox, since, int(state.get("last_uid", 0)), st.scan_max_messages,
            uidvalidity=state.get("uidvalidity"), unread_only=unread,
        ))
    finally:
        client.logout()  # done with the mailbox before the (slower) Claude review
    max_seen = max((m.uid for m in msgs), default=0)
    seen = len(msgs)
    result = _process(db, msgs, claude_client, recheck=unread)
    staged = result["staged"]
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
    return {"scanned": seen, **result, "unread": unread, "imap_commands": client.log}
