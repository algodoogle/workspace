from datetime import date

from app.models import RecurringRule
from app.services.recurrence import advance, missed_count, step


def rule(freq, anchor, interval=1, next_due=None):
    return RecurringRule(title="x", freq=freq, interval=interval, anchor_date=anchor, next_due=next_due or anchor)


def test_weekly_step():
    assert step(rule("weekly", date(2026, 1, 5)), date(2026, 1, 5)) == date(2026, 1, 12)


def test_monthly_clamps_to_month_end_and_recovers():
    r = rule("monthly", date(2026, 1, 31))
    assert step(r, date(2026, 1, 31)) == date(2026, 2, 28)
    assert step(r, date(2026, 2, 28)) == date(2026, 3, 31)
    assert step(r, date(2026, 3, 31)) == date(2026, 4, 30)


def test_yearly_leap_day():
    r = rule("yearly", date(2024, 2, 29))
    assert step(r, date(2024, 2, 29)) == date(2025, 2, 28)


def test_advance_skips_past_today_once():
    r = rule("weekly", date(2026, 1, 1))
    assert missed_count(r, date(2026, 1, 20)) == 3
    advance(r, today=date(2026, 1, 20))
    assert r.next_due == date(2026, 1, 22)


def test_done_early_moves_one_step():
    r = rule("monthly", date(2026, 3, 1))
    advance(r, today=date(2026, 2, 25))
    assert r.next_due == date(2026, 4, 1)
