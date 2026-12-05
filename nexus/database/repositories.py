"""Repository layer. All SQL is parameterized."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Optional

from .db import Database
from .models import Email, Event, Task, PRIORITIES


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() if dt else None


def _dt(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


class SettingsRepo:
    DEFAULTS = {
        "theme": "navy-glass",
        "date_format": "%a, %d %b %Y",
        "time_format": "24h",
        "timezone": "",  # empty = detect from calendar, else system
        "launch_refresh": "1",
        "briefing_time": "08:00",
        "notifications": "1",
        "desktop_notifications": "1",
        "reminder_minutes": "10",
        "close_to_tray": "1",
        "tray_hint_shown": "0",
        "ai_provider": "none",
        "ai_model": "",
        "ai_tone": "concise",
        "gmail_query": "in:inbox newer_than:7d -category:promotions -category:social",
        "user_name": "",
        "expected_google_account": "",  # optional: warn if Zapier is connected to a different account
    }

    def __init__(self, db: Database):
        self.db = db

    def get(self, key: str, default: Optional[str] = None) -> str:
        row = self.db.query("SELECT value FROM settings WHERE key = ?", (key,))
        if row:
            return row[0]["value"]
        return default if default is not None else self.DEFAULTS.get(key, "")

    def get_bool(self, key: str) -> bool:
        return self.get(key) in ("1", "true", "yes")

    def set(self, key: str, value: str) -> None:
        self.db.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )

    def delete(self, key: str) -> None:
        self.db.execute("DELETE FROM settings WHERE key = ?", (key,))


class TaskRepo:
    def __init__(self, db: Database):
        self.db = db

    @staticmethod
    def _row(r) -> Task:
        return Task(
            id=r["id"], title=r["title"], description=r["description"], priority=r["priority"],
            due=_dt(r["due"]), completed=bool(r["completed"]), completed_at=_dt(r["completed_at"]),
            created_at=_dt(r["created_at"]), source=r["source"],
        )

    def add(self, task: Task) -> Task:
        if task.priority not in PRIORITIES:
            raise ValueError(f"Invalid priority {task.priority!r}")
        if not task.title.strip():
            raise ValueError("Task title is required")
        now = datetime.now()
        cur = self.db.execute(
            "INSERT INTO tasks(title, description, priority, due, completed, completed_at, created_at, source)"
            " VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
            (task.title.strip(), task.description, task.priority, _iso(task.due), int(task.completed),
             _iso(task.completed_at), _iso(now), task.source),
        )
        task.id, task.created_at = cur.lastrowid, now
        return task

    def update(self, task: Task) -> None:
        if task.id is None:
            raise ValueError("Task has no id")
        if task.priority not in PRIORITIES:
            raise ValueError(f"Invalid priority {task.priority!r}")
        if not task.title.strip():
            raise ValueError("Task title is required")
        self.db.execute(
            "UPDATE tasks SET title=?, description=?, priority=?, due=?, completed=?, completed_at=? WHERE id=?",
            (task.title.strip(), task.description, task.priority, _iso(task.due), int(task.completed),
             _iso(task.completed_at), task.id),
        )

    def set_completed(self, task_id: int, done: bool) -> None:
        self.db.execute(
            "UPDATE tasks SET completed=?, completed_at=? WHERE id=?",
            (int(done), _iso(datetime.now()) if done else None, task_id),
        )

    def delete(self, task_id: int) -> None:
        self.db.execute("DELETE FROM tasks WHERE id=?", (task_id,))

    def get(self, task_id: int) -> Optional[Task]:
        rows = self.db.query("SELECT * FROM tasks WHERE id=?", (task_id,))
        return self._row(rows[0]) if rows else None

    def all(self) -> list[Task]:
        rows = self.db.query(
            "SELECT * FROM tasks ORDER BY completed ASC,"
            " CASE priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END,"
            " COALESCE(due, '9999') ASC, id DESC"
        )
        return [self._row(r) for r in rows]

    def search(self, text: str = "", view: str = "all", priority: str = "") -> list[Task]:
        tasks = self.all()
        now = datetime.now()
        today_end = now.replace(hour=23, minute=59, second=59)
        t = text.lower().strip()
        out = []
        for task in tasks:
            if t and t not in task.title.lower() and t not in task.description.lower():
                continue
            if priority and task.priority != priority:
                continue
            if view == "today" and (task.completed or not task.due or task.due > today_end):
                continue
            if view == "upcoming" and (task.completed or not task.due or task.due <= today_end):
                continue
            if view == "completed" and not task.completed:
                continue
            if view == "overdue" and not task.overdue:
                continue
            if view == "pending" and task.completed:
                continue
            out.append(task)
        return out


class EmailCacheRepo:
    """Caches email metadata and short previews only; full bodies are never written to disk."""

    def __init__(self, db: Database):
        self.db = db

    def replace(self, emails: list[Email]) -> None:
        now = _iso(datetime.now())
        self.db.replace_all(
            "DELETE FROM email_cache",
            "INSERT OR REPLACE INTO email_cache(id, thread_id, sender_name, sender_email, subject, snippet, received,"
            " unread, important, labels, url, category, cached_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(e.id, e.thread_id, e.sender_name, e.sender_email, e.subject, e.snippet[:300], _iso(e.received),
              int(e.unread), int(e.important), json.dumps(e.labels), e.url, e.category, now) for e in emails],
        )

    def all(self) -> list[Email]:
        rows = self.db.query("SELECT * FROM email_cache ORDER BY received DESC")
        return [Email(id=r["id"], thread_id=r["thread_id"] or "", sender_name=r["sender_name"] or "",
                      sender_email=r["sender_email"] or "", subject=r["subject"] or "", snippet=r["snippet"] or "",
                      received=_dt(r["received"]), unread=bool(r["unread"]), important=bool(r["important"]),
                      labels=json.loads(r["labels"] or "[]"), url=r["url"] or "", category=r["category"] or "Other")
                for r in rows]

    def clear(self) -> None:
        self.db.execute("DELETE FROM email_cache")

    def purge_older_than(self, days: int) -> None:
        self.db.execute("DELETE FROM email_cache WHERE received < ?", (_iso(datetime.now() - timedelta(days=days)),))


class EventCacheRepo:
    def __init__(self, db: Database):
        self.db = db

    def replace(self, events: list[Event]) -> None:
        now = _iso(datetime.now())
        self.db.replace_all(
            "DELETE FROM event_cache",
            "INSERT OR REPLACE INTO event_cache(id, title, start, end, all_day, location, description, meeting_link,"
            " html_link, calendar, status, organizer, cached_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(e.id, e.title, _iso(e.start), _iso(e.end), int(e.all_day), e.location, e.description[:2000],
              e.meeting_link, e.html_link, e.calendar, e.status, e.organizer, now) for e in events],
        )

    def all(self) -> list[Event]:
        rows = self.db.query("SELECT * FROM event_cache ORDER BY start ASC")
        return [Event(id=r["id"], title=r["title"] or "(untitled)", start=_dt(r["start"]), end=_dt(r["end"]),
                      all_day=bool(r["all_day"]), location=r["location"] or "", description=r["description"] or "",
                      meeting_link=r["meeting_link"] or "", html_link=r["html_link"] or "",
                      calendar=r["calendar"] or "primary", status=r["status"] or "", organizer=r["organizer"] or "")
                for r in rows]

    def clear(self) -> None:
        self.db.execute("DELETE FROM event_cache")


class SyncRepo:
    def __init__(self, db: Database):
        self.db = db

    def mark(self, source: str, ok: bool, error: str = "") -> None:
        now = _iso(datetime.now())
        if ok:
            self.db.execute(
                "INSERT INTO sync_state(source, last_success, last_attempt, last_error) VALUES(?,?,?,'')"
                " ON CONFLICT(source) DO UPDATE SET last_success=excluded.last_success,"
                " last_attempt=excluded.last_attempt, last_error=''",
                (source, now, now),
            )
        else:
            self.db.execute(
                "INSERT INTO sync_state(source, last_attempt, last_error) VALUES(?,?,?)"
                " ON CONFLICT(source) DO UPDATE SET last_attempt=excluded.last_attempt, last_error=excluded.last_error",
                (source, now, error[:500]),
            )

    def get(self, source: str) -> dict:
        rows = self.db.query("SELECT * FROM sync_state WHERE source=?", (source,))
        if not rows:
            return {"last_success": None, "last_attempt": None, "last_error": ""}
        r = rows[0]
        return {"last_success": _dt(r["last_success"]), "last_attempt": _dt(r["last_attempt"]),
                "last_error": r["last_error"] or ""}

    def clear(self) -> None:
        self.db.execute("DELETE FROM sync_state")


class Repositories:
    def __init__(self, db: Database):
        self.db = db
        self.settings = SettingsRepo(db)
        self.tasks = TaskRepo(db)
        self.emails = EmailCacheRepo(db)
        self.events = EventCacheRepo(db)
        self.sync = SyncRepo(db)
