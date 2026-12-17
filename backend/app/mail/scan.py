"""On-demand inbox scan. Runs only when the user presses SCAN INBOX or runs the CLI."""
import json
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Meta, TriageItem
from ..services import triage
from ..services.common import local_now, local_today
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
    pending = db.scalar(
        select(func.count()).select_from(TriageItem).where(
            TriageItem.status == "pending", TriageItem.deleted_at.is_(None)
        )
    )
    return {"configured": st.imap_configured, "mailbox": st.imap_mailbox, "pending": pending, **_state(db)}


def scan_inbox(db: Session, client: ReadOnlyIMAP | None = None) -> dict[str, Any]:
    st = get_settings()
    if client is None:
        if not st.imap_configured:
            raise ScanError("Email is not configured. Set IMAP_USER and IMAP_PASSWORD (a Gmail app password).")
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
            uidvalidity=state.get("uidvalidity"),
        ):
            seen += 1
            max_seen = max(max_seen, msg.uid)
            proposal = classify(msg)
            if proposal is None:
                continue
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
            if item is not None:
                staged += 1
        old_validity = state.get("uidvalidity")
        if old_validity and client.uidvalidity and old_validity != client.uidvalidity:
            max_uid = max_seen  # mailbox UIDs were renumbered; start the cursor again
        else:
            max_uid = max(int(state.get("last_uid", 0)), max_seen)
        state.update(
            last_scan_at=local_now().isoformat(timespec="seconds"),
            last_uid=max_uid,
            uidvalidity=client.uidvalidity,
            last_seen=seen,
            last_staged=staged,
        )
        _save_state(db, state)
        db.commit()
    finally:
        client.logout()
    return {"scanned": seen, "staged": staged, "imap_commands": client.log}
