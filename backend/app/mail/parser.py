"""Deterministic, rule-based email classifier (no LLM).

Turns a message into a proposed triage item, or None if it doesn't look actionable.
Rules are ordered; the first match wins.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime
from email.utils import parseaddr
from typing import Any

from .imap_reader import Message


@dataclass
class Proposal:
    proposed_type: str
    payload: dict[str, Any]
    reason: str
    tags: list[str] = field(default_factory=list)


def _rx(*words: str) -> re.Pattern[str]:
    return re.compile(r"\b(" + "|".join(words) + r")\b", re.IGNORECASE)


INTERVIEW = _rx(r"interview", r"phone screen", r"screening call", r"technical (?:test|assessment|round)",
                r"coding (?:challenge|test)", r"assessment centre", r"meet the team", r"schedule (?:a )?(?:call|chat)")
REJECTION = _rx(r"unfortunately", r"not (?:to )?(?:be )?(?:moving|progress)\w* forward", r"other candidates",
                r"unsuccessful", r"decided not to proceed", r"position has been filled")
APPLIED = _rx(r"application (?:received|submitted|confirmation)", r"thank you for (?:your )?appl\w+",
              r"thanks for appl\w+", r"we(?:'ve| have) received your application")
OFFER = _rx(r"offer of employment", r"job offer", r"pleased to offer", r"offer letter")
RECRUITER = _rx(r"recruiter", r"talent (?:acquisition|partner)", r"opportunity at", r"exciting (?:role|opportunity)",
                r"your (?:cv|profile|resume)", r"would you be (?:open|interested)", r"hiring for")
APPOINTMENT = _rx(r"appointment", r"booking (?:confirmed|confirmation|reference)", r"your booking",
                  r"reservation confirmed", r"reminder: your visit", r"check-?up")
BILL = _rx(r"rent", r"invoice", r"bill (?:is )?(?:due|ready|available)", r"payment (?:due|reminder|overdue)",
           r"direct debit", r"statement is (?:ready|available)", r"council tax", r"amount due")
ACTION = _rx(r"action required", r"please (?:review|respond|confirm|complete)", r"deadline",
             r"pull request", r"review requested", r"assigned to you", r"failed", r"build (?:failed|broken)")
JOB_ALERT = _rx(r"job alerts?", r"new jobs?", r"jobs? for you", r"recommended jobs?", r"matching jobs?",
                r"jobs? (?:you|that) (?:may|might) (?:like|be interested)", r"new roles?", r"jobs? matching")
JOB_BOARDS = re.compile(r"indeed|totaljobs|reed\.co|linkedin|cv-?library|glassdoor|monster|adzuna|jobsite|cwjobs|"
                        r"otta|welcometothejungle|guardianjobs|escapethecity", re.I)
NEWSLETTER = _rx(r"unsubscribe", r"view (?:this email )?in (?:your )?browser", r"newsletter")

URL = re.compile(r"https?://[^\s<>\"')\]]+")
MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec"
DATE_PATTERNS = [
    re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({MONTHS})[a-z]*\.?,?\s*(\d{{4}})?", re.I),
    re.compile(rf"\b({MONTHS})[a-z]*\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s*(\d{{4}})?", re.I),
    re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"),
    re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b"),  # dd/mm/yyyy (UK)
]
TIME = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\b([01]?\d|2[0-3]):([0-5]\d)\b", re.I)
_MONTH_NUM = {m: i + 1 for i, m in enumerate(MONTHS.replace("|sept", "").split("|"))}


def _month(name: str) -> int:
    return _MONTH_NUM.get(name[:3].lower(), 0)


def extract_datetime(text: str, ref: datetime | None) -> datetime | None:
    ref = ref or datetime.now()
    found = None
    for i, pat in enumerate(DATE_PATTERNS):
        m = pat.search(text)
        if not m:
            continue
        try:
            if i == 0:
                d, mo, y = int(m.group(1)), _month(m.group(2)), int(m.group(3) or ref.year)
            elif i == 1:
                mo, d, y = _month(m.group(1)), int(m.group(2)), int(m.group(3) or ref.year)
            elif i == 2:
                y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            else:
                d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            found = datetime(y, mo, d)
            if not m.group(0)[-4:].isdigit() and found.date() < ref.date():
                found = found.replace(year=found.year + 1)
            break
        except (ValueError, TypeError):
            continue
    if found is None:
        return None
    t = TIME.search(text)
    if t:
        if t.group(3):
            h = int(t.group(1)) % 12 + (12 if t.group(3).lower() == "pm" else 0)
            mi = int(t.group(2) or 0)
        else:
            h, mi = int(t.group(4)), int(t.group(5))
        found = found.replace(hour=h, minute=mi)
    return found


def _company(sender: str, subject: str) -> str:
    name, addr = parseaddr(sender)
    m = re.search(r"\b(?:at|with|from)\s+([A-Z][\w&.\- ]{1,40}?)(?:[!,.:\-]|\s+(?:for|is|-)|$)", subject)
    if m:
        return m.group(1).strip()
    domain = addr.split("@")[-1] if "@" in addr else ""
    generic = {"gmail", "outlook", "hotmail", "yahoo", "icloud", "greenhouse", "lever", "workday",
               "myworkday", "smartrecruiters", "linkedin", "indeed", "ashbyhq", "teamtailor"}
    parts = [p for p in domain.split(".") if p not in ("com", "co", "uk", "io", "org", "net", "mail", "email")]
    if parts and parts[-1].lower() not in generic:
        return parts[-1].capitalize()
    return name.split(" via ")[-1].strip() or (domain or "Unknown")


def classify(msg: Message) -> Proposal | None:
    subject = msg.subject.strip()
    text = f"{subject}\n{msg.text[:5000]}"
    head = f"{subject}\n{msg.text[:1500]}"
    urls = URL.findall(msg.text)
    url = urls[0] if urls else ""
    when = extract_datetime(head, msg.date.replace(tzinfo=None) if msg.date else None)
    sender_name = parseaddr(msg.sender)[0] or parseaddr(msg.sender)[1]

    def task(title: str, domain: str, reason: str, tags: list[str], priority: str = "normal", due=None) -> Proposal:
        return Proposal(
            "job_task" if domain == "job" else "life_task",
            {
                "title": title[:300],
                "description_md": f"From: {msg.sender}\nSubject: {subject}\n\n> " + msg.text[:800].replace("\n", "\n> "),
                "domain": domain,
                "priority": priority,
                "tags": tags,
                "due_at": due.isoformat() if due else None,
                "url": url,
            },
            reason,
        )

    is_newsletter = bool(NEWSLETTER.search(msg.text[-3000:])) and not (INTERVIEW.search(head) or OFFER.search(head))

    if OFFER.search(head):
        return task(f"Respond to offer: {_company(msg.sender, subject)}", "job", "Job offer", ["job", "offer"], "urgent", when)
    if INTERVIEW.search(head) and not REJECTION.search(head):
        return task(f"Interview: {_company(msg.sender, subject)}", "job", "Interview invite or scheduling",
                    ["job", "interview"], "high", when)
    if REJECTION.search(head) and (APPLIED.search(text) or re.search(r"appl\w+|position|role|candida", head, re.I)):
        return task(f"Close application: {_company(msg.sender, subject)}", "job",
                    "Application rejected: mark job closed", ["job", "closed"], "low")
    if APPLIED.search(head):
        return Proposal(
            "job",
            {"company": _company(msg.sender, subject), "role": subject[:200], "stage": "applied",
             "url": url, "notes_md": f"Confirmation from {msg.sender}", "tags": ["job"]},
            "Application confirmation",
        )
    board = JOB_BOARDS.search(msg.sender) or JOB_BOARDS.search(head)
    if board and JOB_ALERT.search(head):
        board = board.group(0)
        return task(f"Review job alert: {subject or board}", "job", f"Job alert ({board.capitalize()})",
                    ["job", "alert"], "normal")
    if RECRUITER.search(head) and not is_newsletter:
        return task(f"Reply to recruiter: {sender_name}", "job", "Recruiter outreach", ["job", "recruiter"], "high")
    if APPOINTMENT.search(head) and not is_newsletter:
        return task(f"Appointment: {subject or sender_name}", "life", "Appointment confirmation",
                    ["appointment"], "normal", when)
    if BILL.search(head) and not is_newsletter:
        return task(f"Pay: {subject or sender_name}", "life", "Bill or rent reminder", ["bill", "errand"], "high", when)
    if ACTION.search(head) and not is_newsletter:
        return task(f"Action: {subject or sender_name}", "life", "Action item", ["action"], "normal", when)
    return None


def fallback(msg: Message) -> Proposal:
    """For an unread email no rule matched: still suggest something the user can add or discard."""
    sender_name = parseaddr(msg.sender)[0] or parseaddr(msg.sender)[1] or "unknown sender"
    urls = URL.findall(msg.text)
    return Proposal(
        "life_task",
        {
            "title": f"Check email: {msg.subject.strip() or sender_name}"[:300],
            "description_md": f"From: {msg.sender}\nSubject: {msg.subject}\n\n> " + msg.text[:800].replace("\n", "\n> "),
            "domain": "life",
            "priority": "low",
            "tags": ["email"],
            "due_at": None,
            "url": urls[0] if urls else "",
        },
        "Unread email",
    )
