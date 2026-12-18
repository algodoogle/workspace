"""Workspace-wide tag changes: rename, delete and colour.

Tags are plain strings on each row, so a rename or delete rewrites every live row that
carries the tag. Colours live in one `meta` row ({tag: colour}) and travel with /api/sync.
"""
import json
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import announce_change
from ..models import Idea, Job, Meta, Project, RecurringRule, Task, TriageItem
from .common import Invalid

COLORS_KEY = "tag_colors"
PALETTE = ("cyan", "green", "pink", "yellow", "orange", "purple", "slate")
_HEX = re.compile(r"#[0-9a-f]{6}")


def normalize(name: str) -> str:
    tag = name.strip().lstrip("#").lower()
    if not tag:
        raise Invalid("Tag name is empty")
    if len(tag) > 40:
        raise Invalid("Tag name is too long (40 characters at most)")
    if re.search(r"[\s,#]", tag):
        raise Invalid("A tag can't contain spaces, commas or #")
    return tag


def _key(name: str) -> str:
    return name.strip().lstrip("#").lower()


def get_colors(db: Session) -> dict[str, str]:
    row = db.get(Meta, COLORS_KEY)
    return json.loads(row.value) if row and row.value else {}


def _save_colors(db: Session, colors: dict[str, str]) -> None:
    row = db.get(Meta, COLORS_KEY)
    if row is None:
        row = Meta(key=COLORS_KEY)
        db.add(row)
    row.value = json.dumps(colors, sort_keys=True)


def _swap(tags: list[str], old: str, new: str | None) -> list[str] | None:
    """The list with `old` replaced (or dropped), without duplicates. None if it isn't there."""
    if all(_key(t) != old for t in tags):
        return None
    out: list[str] = []
    for t in tags:
        if _key(t) == old:
            if new is None:
                continue
            t = new
        if t not in out:
            out.append(t)
    return out


def _rewrite(db: Session, old: str, new: str | None) -> int:
    changed = 0
    for model in (Task, Project, Job, RecurringRule, Idea):
        for obj in db.scalars(select(model).where(model.deleted_at.is_(None))):
            tags = _swap(obj.tags or [], old, new)
            if tags is None:
                continue
            obj.tags = tags
            if isinstance(obj, Idea):
                # An idea's tags are read from #words in its text, so the text has to follow.
                obj.body_md = re.sub(
                    rf"(^|\s)#{re.escape(old)}(?![\w-])",
                    lambda m: f"{m[1]}#{new}" if new else f"{m[1]}{old}",
                    obj.body_md,
                    flags=re.IGNORECASE,
                )
            changed += 1
    # Suggestions still waiting for approval would otherwise bring the old tag back.
    for item in db.scalars(select(TriageItem).where(TriageItem.deleted_at.is_(None), TriageItem.status == "pending")):
        raw = (item.payload or {}).get("tags")
        tags = _swap(raw, old, new) if isinstance(raw, list) else None
        if tags is not None:
            item.payload = {**item.payload, "tags": tags}
            changed += 1
    return changed


def rename_tag(db: Session, name: str, new_name: str) -> int:
    old, new = _key(name), normalize(new_name)
    if old == new:
        return 0
    changed = _rewrite(db, old, new)
    colors = get_colors(db)
    if old in colors:
        color = colors.pop(old)
        colors.setdefault(new, color)  # merging into a coloured tag keeps that tag's colour
        _save_colors(db, colors)
    db.flush()
    announce_change(db)
    return changed


def delete_tag(db: Session, name: str) -> int:
    old = _key(name)
    changed = _rewrite(db, old, None)
    colors = get_colors(db)
    if colors.pop(old, None) is not None:
        _save_colors(db, colors)
    db.flush()
    announce_change(db)
    return changed


def set_color(db: Session, name: str, color: str) -> None:
    """Set a palette name or #rrggbb. An empty string goes back to the automatic colour."""
    tag, color = _key(name), color.strip().lower()
    if color and color not in PALETTE and not _HEX.fullmatch(color):
        raise Invalid("Unknown colour")
    colors = get_colors(db)
    if color:
        colors[tag] = color
    else:
        colors.pop(tag, None)
    _save_colors(db, colors)
    db.flush()
    announce_change(db)
