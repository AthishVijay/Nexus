"""Turns retrieved data into compact context for the AI, and into a deterministic summary without AI."""
from __future__ import annotations

from datetime import datetime, timedelta

from ..database.models import Email, Event, Task, PRIORITY_LABELS


def fmt_time(dt: datetime | None) -> str:
    return dt.strftime("%H:%M") if dt else ""


def build_context(emails: list[Email], events: list[Event], tasks: list[Task], now: datetime | None = None,
                  max_emails: int = 30) -> str:
    """Plain-text snapshot of *retrieved* data only. Labeled so the model knows its boundaries."""
    now = now or datetime.now()
    lines = [f"Current local time: {now:%A %d %B %Y, %H:%M}", ""]
    lines.append(f"## Calendar events (retrieved, {len(events)} in sync window)")
    for e in events[:60]:
        when = f"{e.start:%a %d %b}" + ("" if e.all_day else f" {fmt_time(e.start)}–{fmt_time(e.end)}")
        if e.all_day:
            when += " (all day)"
        extra = "; ".join(x for x in [e.location, e.meeting_link] if x)
        lines.append(f"- {when}: {e.title}" + (f" [{extra}]" if extra else ""))
    if not events:
        lines.append("- (none retrieved)")
    lines += ["", f"## Recent emails (retrieved headers + previews, {len(emails)} total)"]
    for m in emails[:max_emails]:
        flags = ",".join(f for f, on in (("UNREAD", m.unread), ("IMPORTANT", m.important)) if on)
        when = f"{m.received:%a %d %b %H:%M}" if m.received else ""
        lines.append(f"- [{m.category}{',' + flags if flags else ''}] {when} from {m.sender_display}"
                     f" <{m.sender_email}>: {m.subject} — {m.snippet[:160]}")
    if not emails:
        lines.append("- (none retrieved)")
    lines += ["", "## Local tasks"]
    for t in tasks:
        if t.completed:
            continue
        due = f" due {t.due:%a %d %b %H:%M}" if t.due else ""
        lines.append(f"- [{PRIORITY_LABELS[t.priority]}{', OVERDUE' if t.overdue else ''}] {t.title}{due}")
    if not any(not t.completed for t in tasks):
        lines.append("- (no open tasks)")
    return "\n".join(lines)


def offline_insight(emails: list[Email], events: list[Event], tasks: list[Task], now: datetime | None = None) -> list[str]:
    """Deterministic, honest summary built only from what exists."""
    now = now or datetime.now()
    today = now.date()
    out: list[str] = []
    todays = [e for e in events if e.start and (e.start.date() == today or (e.all_day and e.start.date() <= today < (e.end or e.start).date()))]
    if todays:
        timed = [e for e in todays if not e.all_day and e.end and e.end > now]
        nxt = min(timed, key=lambda e: e.start) if timed else None
        s = f"{len(todays)} event{'s' if len(todays) != 1 else ''} today"
        if nxt:
            s += f"; next is {nxt.title} at {fmt_time(nxt.start)}"
        out.append(s + ".")
    else:
        out.append("No calendar events today.")
    week = [e for e in events if e.start and today < e.start.date() <= today + timedelta(days=7)]
    if week:
        first = week[0]
        out.append(f"{len(week)} event{'s' if len(week) != 1 else ''} in the next 7 days, starting with "
                   f"{first.title} on {first.start:%a %d %b}.")
    unread_imp = [m for m in emails if m.unread and m.important and m.category not in ("Notifications", "Finance")]
    if unread_imp:
        names = ", ".join(dict.fromkeys(m.sender_display for m in unread_imp[:3]))
        out.append(f"{len(unread_imp)} important unread email{'s' if len(unread_imp) != 1 else ''} (from {names}).")
    overdue = [t for t in tasks if t.overdue]
    due_today = [t for t in tasks if not t.completed and t.due and t.due.date() == today and not t.overdue]
    if overdue:
        out.append(f"{len(overdue)} overdue task{'s' if len(overdue) != 1 else ''}: {overdue[0].title}"
                   + (" and more." if len(overdue) > 1 else "."))
    if due_today:
        out.append(f"{len(due_today)} task{'s' if len(due_today) != 1 else ''} due today.")
    return out
