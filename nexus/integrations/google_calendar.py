"""Google Calendar via Zapier MCP (read-only).

Find Events output schema verified with inspect_zapier_actions(include_output_schema): start{dateTime},
end{dateTime}, summary, description, location, hangoutLink, htmlLink, conferenceData, organizer, status.
All-day events carry start.date instead of start.dateTime (Google Calendar API convention).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..config import CALENDAR_API, CALENDAR_CREATE_EVENT, CALENDAR_FIND_EVENTS, CALENDAR_INFO
from ..database.models import Event
from .zapier_mcp import ZapierMCPClient

log = logging.getLogger(__name__)


def local_zone(name: str = "") -> Any:
    if name:
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            log.warning("Unknown timezone %r, using system timezone", name)
    return datetime.now().astimezone().tzinfo


def _pick(item: dict, nested: str, key: str) -> Any:
    v = item.get(nested)
    if isinstance(v, dict) and v.get(key):
        return v[key]
    return item.get(f"{nested}__{key}")


def _to_local(value: str, tz) -> Optional[datetime]:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz).replace(tzinfo=None)


def _meeting_link(item: dict) -> str:
    if item.get("hangoutLink"):
        return item["hangoutLink"]
    conf = item.get("conferenceData") or {}
    eps = conf.get("entryPoints") if isinstance(conf, dict) else None
    if isinstance(eps, list):
        for ep in eps:
            if isinstance(ep, dict) and ep.get("entryPointType") == "video" and ep.get("uri"):
                return ep["uri"]
    for text in (item.get("location") or "", item.get("description") or ""):
        for token in str(text).split():
            if token.startswith("https://") and any(h in token for h in ("meet.google", "zoom.us", "teams.microsoft")):
                return token.strip("<>()\"'")
    return ""


def parse_event(item: dict, tz, calendar: str = "primary") -> Optional[Event]:
    if not isinstance(item, dict) or not item.get("id"):
        return None
    if item.get("status") == "cancelled":
        return None
    start_dt, end_dt = _pick(item, "start", "dateTime"), _pick(item, "end", "dateTime")
    start_d, end_d = _pick(item, "start", "date"), _pick(item, "end", "date")
    all_day = bool(start_d and not start_dt)
    if all_day:
        try:
            start = datetime.fromisoformat(start_d)
            end = datetime.fromisoformat(end_d) if end_d else start + timedelta(days=1)
        except ValueError:
            return None
    else:
        start = _to_local(start_dt, tz) if start_dt else None
        end = _to_local(end_dt, tz) if end_dt else None
    org = item.get("organizer") or {}
    return Event(
        id=str(item["id"]), title=(item.get("summary") or "(untitled event)").strip(), start=start, end=end,
        all_day=all_day, location=(item.get("location") or "").strip(),
        description=(item.get("description") or "").strip(), meeting_link=_meeting_link(item),
        html_link=item.get("htmlLink") or "", calendar=calendar, status=item.get("status") or "confirmed",
        organizer=(org.get("displayName") or org.get("email") or "") if isinstance(org, dict) else "",
    )


class CalendarService:
    def __init__(self, client: ZapierMCPClient):
        self.client = client

    def timezone_name(self, calendar_id: str = "primary") -> str:
        out = self.client.read_action(CALENDAR_API, CALENDAR_INFO, {"calendar_id": calendar_id})
        items = out.get("results", [out]) if isinstance(out, dict) else (out or [])
        for it in items:
            if isinstance(it, dict):
                tz = it.get("timeZone") or it.get("time_zone") or it.get("timezone")
                if tz:
                    return tz
        return ""

    def create_event(self, params: dict, tz, *, user_confirmed: bool) -> Optional[Event]:
        out = self.client.write_action(CALENDAR_API, CALENDAR_CREATE_EVENT, params, user_confirmed=user_confirmed)
        items = out.get("results", [out]) if isinstance(out, dict) else (out if isinstance(out, list) else [])
        for it in items:
            ev = parse_event(it, tz, params.get("calendarid", "primary")) if isinstance(it, dict) else None
            if ev:
                log.info("Created one calendar event")
                return ev
        return None

    def fetch(self, start: datetime, end: datetime, tz, calendar_id: str = "primary") -> list[Event]:
        aware_start = start.replace(tzinfo=tz) if start.tzinfo is None else start
        aware_end = end.replace(tzinfo=tz) if end.tzinfo is None else end
        params = {
            "calendarid": calendar_id,
            "end_time": aware_start.isoformat(),   # events that end after window start
            "start_time": aware_end.isoformat(),   # events that start before window end
            "expand_recurring": True,
            "ordering": "startTime",
        }
        out = self.client.read_action(CALENDAR_API, CALENDAR_FIND_EVENTS, params)
        items = out.get("results", []) if isinstance(out, dict) else (out if isinstance(out, list) else [])
        events = [e for e in (parse_event(i, tz, calendar_id) for i in items) if e]
        events.sort(key=lambda e: e.start or datetime.max)
        log.info("Fetched %d calendar events", len(events))
        return events


def event_params(title: str, start: datetime, end: datetime, all_day: bool, tz, location: str = "",
                 description: str = "", calendar_id: str = "primary") -> dict:
    """Parameters for Zapier's 'Create Detailed Event' (fields verified with inspect_zapier_actions)."""
    title = title.strip()
    if not title:
        raise ValueError("The event needs a title.")
    if all_day:
        if end.date() < start.date():
            raise ValueError("The event can't end before it starts.")
        # Google stores all-day ends as the day *after* the last day.
        s, e = start.date().isoformat(), (end.date() + timedelta(days=1)).isoformat()
    else:
        if end <= start:
            raise ValueError("The event must end after it starts.")
        s = (start.replace(tzinfo=tz) if start.tzinfo is None else start).isoformat()
        e = (end.replace(tzinfo=tz) if end.tzinfo is None else end).isoformat()
    params = {"calendarid": calendar_id, "summary": title[:250], "all_day": "yes" if all_day else "no",
              "start__dateTime": s, "end__dateTime": e, "reminders__useDefault": "yes"}
    if location.strip():
        params["location"] = location.strip()[:500]
    if description.strip():
        params["description"] = description.strip()[:4000]
    return params


def check_created(created: Optional[Event], start: datetime, end: datetime, all_day: bool) -> str:
    """Compare what Google stored with what the user approved. Returns a warning, or '' if it matches."""
    if created is None or created.start is None:
        return "The event was created, but Zapier didn't return its details. Check it in Google Calendar."
    if all_day:
        last_day = (created.end - timedelta(days=1)).date() if created.end else created.start.date()
        if created.start.date() != start.date() or last_day != end.date():
            return (f"Google stored it as {created.start:%d %b}–{last_day:%d %b}, not "
                    f"{start:%d %b}–{end:%d %b}. Adjust it in Google Calendar if needed.")
    elif abs((created.start - start).total_seconds()) > 60:
        return f"Google stored the start as {created.start:%d %b %H:%M}. Check the timezone in Settings."
    return ""
