"""Assembles the daily briefing and the unified timeline from real data only."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from ..ai.summarizer import offline_insight
from ..database.models import Email, Event, Task


@dataclass
class TimelineItem:
    when: datetime
    kind: str  # event | email | task
    title: str
    subtitle: str = ""
    ref: object = None
    all_day: bool = False
    end: datetime | None = None


@dataclass
class Briefing:
    generated: datetime
    schedule: list[Event] = field(default_factory=list)
    important_emails: list[Email] = field(default_factory=list)
    priorities: list[Task] = field(default_factory=list)
    upcoming: list[TimelineItem] = field(default_factory=list)
    insight: list[str] = field(default_factory=list)
    ai_summary: str = ""


def events_on(events: list[Event], day) -> list[Event]:
    out = []
    for e in events:
        if not e.start:
            continue
        if e.all_day:
            end = (e.end or e.start + timedelta(days=1)).date()
            if e.start.date() <= day < end:
                out.append(e)
        elif e.start.date() == day or (e.end and e.start.date() < day <= e.end.date()):
            out.append(e)
    return sorted(out, key=lambda e: (not e.all_day, e.start))


def deadlines(tasks: list[Task], events: list[Event], days: int = 14) -> list[TimelineItem]:
    now = datetime.now()
    horizon = now + timedelta(days=days)
    items = [TimelineItem(t.due, "task", t.title, f"Task · {t.priority.title()}", t)
             for t in tasks if not t.completed and t.due and t.due <= horizon]
    kw = ("deadline", "due", "submission", "submit", "exam", "last date")
    items += [TimelineItem(e.start, "event", e.title, "Calendar deadline", e, e.all_day, e.end)
              for e in events if e.start and now.date() <= e.start.date() and e.start <= horizon
              and any(k in e.title.lower() for k in kw)]
    return sorted(items, key=lambda i: i.when)


def unified_timeline(day, emails: list[Email], events: list[Event], tasks: list[Task]) -> list[TimelineItem]:
    items: list[TimelineItem] = []
    for e in events_on(events, day):
        sub = " · ".join(x for x in [e.location, "Video call" if e.meeting_link else ""] if x)
        items.append(TimelineItem(e.start if not e.all_day else datetime.combine(day, datetime.min.time()),
                                  "event", e.title, sub or "Calendar", e, e.all_day, e.end))
    for m in emails:
        if (m.received and m.received.date() == day and m.category not in ("Notifications", "Finance")
                and (m.important or m.category in ("College", "Projects", "Personal"))):
            items.append(TimelineItem(m.received, "email", m.subject, f"Email · {m.sender_display}", m))
    for t in tasks:
        if t.due and t.due.date() == day:
            items.append(TimelineItem(t.due, "task", t.title,
                                      f"Task · {t.priority.title()}" + (" · done" if t.completed else ""), t))
    return sorted(items, key=lambda i: (not i.all_day, i.when))


def build_briefing(emails: list[Email], events: list[Event], tasks: list[Task]) -> Briefing:
    now = datetime.now()
    today = now.date()
    open_tasks = [t for t in tasks if not t.completed]
    prio_rank = {"urgent": 0, "high": 1, "medium": 2, "low": 3}
    priorities = sorted(
        [t for t in open_tasks if t.overdue or (t.due and t.due.date() <= today) or t.priority in ("urgent", "high")],
        key=lambda t: (not t.overdue, prio_rank[t.priority], t.due or datetime.max))[:6]
    important = [m for m in emails if m.unread and (m.important or m.category in ("College", "Projects", "Personal"))
                 and m.category not in ("Notifications", "Finance")][:6]
    upcoming = [TimelineItem(e.start, "event", e.title, e.location or "Calendar", e, e.all_day, e.end)
                for e in events if e.start and today < e.start.date() <= today + timedelta(days=7)]
    upcoming += [d for d in deadlines(tasks, events) if d.when.date() > today and d.kind == "task"]
    upcoming.sort(key=lambda i: i.when)
    return Briefing(generated=now, schedule=events_on(events, today), important_emails=important,
                    priorities=priorities, upcoming=upcoming[:8], insight=offline_insight(emails, events, tasks, now))
