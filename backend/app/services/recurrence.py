"""Recurring rules, handled only on explicit user action.

Nothing here runs on a schedule. "Due" is computed when read (next_due <= today).
The user then presses ADD (make a task for this occurrence), DONE (log it as done
without making a task) or SKIP (move on). Each advances next_due past today, so a
missed rule shows one prompt (with a missed count), never a pile of copies.
"""
import calendar
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import utcnow
from ..models import RecurringRule, Task
from .common import local_today
from .items import create_task


def _add_months(d: date, months: int, anchor_day: int) -> date:
    m = d.month - 1 + months
    year, month = d.year + m // 12, m % 12 + 1
    day = min(anchor_day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def step(rule: RecurringRule, d: date) -> date:
    n = max(1, rule.interval or 1)
    if rule.freq == "daily":
        return d + timedelta(days=n)
    if rule.freq == "weekly":
        return d + timedelta(weeks=n)
    if rule.freq == "monthly":
        return _add_months(d, n, rule.anchor_date.day)
    if rule.freq == "yearly":
        return _add_months(d, 12 * n, rule.anchor_date.day)
    raise ValueError(f"unknown freq {rule.freq}")


def missed_count(rule: RecurringRule, today: date) -> int:
    """Occurrences due up to today that have not been handled (at least 1 if due)."""
    count, d = 0, rule.next_due
    while d <= today and count < 100:
        count += 1
        d = step(rule, d)
    return count


def advance(rule: RecurringRule, today: date | None = None) -> date:
    today = today or local_today()
    nxt = step(rule, rule.next_due)
    while nxt <= today:
        nxt = step(rule, nxt)
    rule.next_due = nxt
    return nxt


def due_rules(db: Session, today: date | None = None) -> list[RecurringRule]:
    today = today or local_today()
    return list(
        db.scalars(
            select(RecurringRule)
            .where(
                RecurringRule.deleted_at.is_(None),
                RecurringRule.active.is_(True),
                RecurringRule.next_due <= today,
            )
            .order_by(RecurringRule.next_due, RecurringRule.id)
        )
    )


def act_add(db: Session, rule: RecurringRule, today: date | None = None) -> Task:
    """ADD: make a task for the current occurrence, then advance the rule."""
    from datetime import datetime, time

    due = rule.next_due
    task = create_task(
        db,
        {
            "title": rule.title,
            "description_md": rule.description_md,
            "domain": rule.domain,
            "priority": rule.priority,
            "tags": list(rule.tags or []),
            "project_id": rule.project_id,
            "recurrence_id": rule.id,
            "due_at": datetime.combine(due, time(0, 0)),
        },
    )
    advance(rule, today)
    db.flush()
    return task


def act_done(db: Session, rule: RecurringRule, today: date | None = None) -> RecurringRule:
    rule.last_done_at = utcnow()
    advance(rule, today)
    db.flush()
    return rule


def act_skip(db: Session, rule: RecurringRule, today: date | None = None) -> RecurringRule:
    advance(rule, today)
    db.flush()
    return rule
