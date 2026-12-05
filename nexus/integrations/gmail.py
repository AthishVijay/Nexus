"""Gmail via Zapier MCP (read-only): retrieval, parsing, categorization and deadline hints.

Output shape verified against a live 'Find Email' result: each item carries id, thread_id,
message_url, from{name,email}, subject, date (RFC 2822), labels[], body_plain, raw.snippet.
"""
from __future__ import annotations

import html
import logging
import re
from datetime import datetime
from email.utils import parseaddr, parsedate_to_datetime
from typing import Any, Optional

from ..config import GMAIL_API, GMAIL_FIND_EMAILS
from ..database.models import Email
from .zapier_mcp import ZapierMCPClient

log = logging.getLogger(__name__)

FINANCE = re.compile(r"\b(bank|hdfc|icici|sbi|axis|upi|payment|paid|transaction|txn|invoice|receipt|refund|"
                     r"easebuzz|razorpay|paytm|phonepe|gpay|statement|credit card|debit)\b", re.I)
COLLEGE = re.compile(r"(\.edu\b|\.edu\.|\.ac\.in\b|\bcollege\b|\buniversity\b|\bassignment\b|"
                     r"\bsemester\b|\bexam\b|\binternal\b|\blecture\b|\bprincipal\b|\bfest\b|\bhod\b)", re.I)
PROJECTS = re.compile(r"\b(github|gitlab|kaggle|hackathon|project|repo|pull request|competition|challenge|"
                      r"deploy|build|devpost|leetcode|codeforces)\b", re.I)
NOTIFY_SENDER = re.compile(r"(no-?reply|notifications?|alerts?|mailer-daemon|updates@|news@|digest)", re.I)
NOTIFY_SUBJECT = re.compile(r"(security alert|verify|verification|sign-?in|password|two-factor|2fa|code|"
                            r"you shared|policy reminder|newsletter)", re.I)
ACTION_WORDS = re.compile(r"\b(please|kindly|could you|can you|reply|respond|submit|register|confirm|review|"
                          r"rsvp|complete|pay|deadline|due|last date|by)\b", re.I)

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
DATE_DMY = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?:\s*(?:and|&|-|–|to)\s*(\d{{1,2}})(?:st|nd|rd|th)?)?\s+{_MON},?\s+(\d{{4}})", re.I)
DATE_MDY = re.compile(rf"\b{_MON}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})", re.I)
DATE_NUM = re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-](20\d{2})\b")
DEADLINE_WORDS = re.compile(r"\b(deadline|due|last date|closes?|submit|submission|register|registration|by|before|"
                            r"until|entry)\b", re.I)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(text or "")).strip()


def _parse_date(value: Any) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(str(value))
    except (TypeError, ValueError):
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt


def _sender(item: dict) -> tuple[str, str]:
    f = item.get("from")
    if isinstance(f, dict):
        return _clean(f.get("name", "")), (f.get("email") or "").strip()
    if isinstance(f, str):
        name, addr = parseaddr(f)
        return _clean(name), addr
    hdrs = ((item.get("raw") or {}).get("payload") or {}).get("headers") or {}
    if isinstance(hdrs, dict) and hdrs.get("From"):
        name, addr = parseaddr(hdrs["From"])
        return _clean(name), addr
    return "", ""


def categorize(e: Email) -> str:
    hay = f"{e.sender_name} {e.sender_email} {e.subject} {e.snippet}"
    sender = f"{e.sender_name} {e.sender_email}"
    if FINANCE.search(hay):
        return "Finance"
    if COLLEGE.search(sender) or COLLEGE.search(e.subject):
        return "College"
    if NOTIFY_SUBJECT.search(e.subject) or (NOTIFY_SENDER.search(e.sender_email) and not PROJECTS.search(e.subject)):
        return "Notifications"
    if PROJECTS.search(hay):
        return "Projects"
    if e.important:
        return "Important"
    if "CATEGORY_PERSONAL" in e.labels:
        return "Personal"
    return "Other"


def parse_item(item: dict) -> Optional[Email]:
    if not isinstance(item, dict):
        return None
    raw = item.get("raw") or {}
    mid = str(item.get("message_id") or item.get("id") or raw.get("id") or "")
    if not mid:
        return None
    labels = item.get("labels") or raw.get("labelIds") or []
    if isinstance(labels, str):
        labels = [l.strip() for l in labels.split(",") if l.strip()]
    name, addr = _sender(item)
    body = item.get("body_plain") or ""
    snippet = _clean(raw.get("snippet") or item.get("snippet") or body[:240])
    e = Email(
        id=mid, thread_id=str(item.get("thread_id") or raw.get("threadId") or ""),
        sender_name=name, sender_email=addr, subject=_clean(item.get("subject") or "(no subject)"),
        snippet=snippet[:300], received=_parse_date(item.get("date")), unread="UNREAD" in labels,
        important="IMPORTANT" in labels, labels=list(labels), url=item.get("message_url") or "",
        body=_clean(body)[:8000],
    )
    e.category = categorize(e)
    return e


def extract_dates(text: str) -> list[tuple[datetime, str, Optional[datetime]]]:
    """Explicit calendar dates in text: (start, surrounding phrase, range end or None). No relative-date guessing."""
    out: list[tuple[datetime, str, Optional[datetime]]] = []
    seen = set()

    def add(d: int, m: int, y: int, start: int, end: int, d2: Optional[int] = None):
        try:
            dt = datetime(y, m, d)
            dt2 = datetime(y, m, d2) if d2 and d2 > d else None
        except ValueError:
            return
        ctx = text[max(0, start - 60): min(len(text), end + 20)].strip()
        if dt.date() not in seen:
            seen.add(dt.date())
            out.append((dt, ctx, dt2))

    for m in DATE_DMY.finditer(text):
        add(int(m.group(1)), MONTHS[m.group(3).lower()[:3]], int(m.group(4)), m.start(), m.end(),
            int(m.group(2)) if m.group(2) else None)
    for m in DATE_MDY.finditer(text):
        add(int(m.group(2)), MONTHS[m.group(1).lower()[:3]], int(m.group(3)), m.start(), m.end())
    for m in DATE_NUM.finditer(text):
        add(int(m.group(1)), int(m.group(2)), int(m.group(3)), m.start(), m.end())
    return sorted(out, key=lambda t: t[0])


def suggest_actions(e: Email) -> list[dict]:
    """Heuristic action items (used when no AI provider is configured). Never auto-applied.

    Dates near deadline wording become deadlines; other explicit future dates in non-notification
    mail become possible events. Times aren't guessed, so these are all-day by default.
    """
    if e.category in ("Notifications", "Finance"):
        return []
    text = f"{e.subject}. {e.body or e.snippet}"
    suggestions = []
    now = datetime.now()
    for dt, ctx, end in extract_dates(text):
        if dt.date() < now.date():
            continue
        is_deadline = bool(DEADLINE_WORDS.search(ctx))
        when = dt.strftime("%a %d %b %Y") + (f" – {end:%a %d %b}" if end else "")
        suggestions.append({
            "title": e.subject[:70],
            "due": dt.replace(hour=9),
            "end": end.replace(hour=9) if end else None,
            "all_day": True,
            "reason": f"{'Deadline' if is_deadline else 'Date'} mentioned: {when} — “…{_clean(ctx)[-100:]}”",
        })
    if not suggestions and ACTION_WORDS.search(e.subject):
        suggestions.append({"title": f"Follow up: {e.subject[:70]}", "due": None, "end": None, "all_day": None,
                            "reason": "The subject line reads like a request."})
    return suggestions[:3]


class GmailService:
    def __init__(self, client: ZapierMCPClient):
        self.client = client

    def fetch(self, query: str) -> list[Email]:
        out = self.client.read_action(GMAIL_API, GMAIL_FIND_EMAILS, {"query": query})
        items = out.get("results", []) if isinstance(out, dict) else (out if isinstance(out, list) else [])
        emails = [e for e in (parse_item(i) for i in items) if e]
        emails.sort(key=lambda e: e.received or datetime.min, reverse=True)
        log.info("Fetched %d email headers from Gmail", len(emails))  # counts only, no content
        return emails

    def search(self, text: str) -> list[Email]:
        safe = text.replace('"', "").strip()
        return self.fetch(f"{safe} newer_than:90d") if safe else []
