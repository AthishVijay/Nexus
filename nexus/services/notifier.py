"""Desktop notifications (notify-send / freedesktop) and reminders for meetings and tasks coming due."""
from __future__ import annotations

import logging
import math
import os
import shutil
import subprocess
from datetime import datetime, timedelta
from typing import Callable, Optional

from PySide6.QtCore import QObject, QTimer

log = logging.getLogger(__name__)


class DesktopNotifier:
    """Sends a desktop notification. Text may come from emails/events, so it is passed after `--`
    (never parsed as options) and truncated."""

    def __init__(self, icon_path: str = "", fallback: Optional[Callable[[str, str], None]] = None):
        self.icon_path = icon_path
        self.fallback = fallback  # e.g. QSystemTrayIcon.showMessage when notify-send is missing
        self._bin = shutil.which("notify-send")

    @property
    def disabled_by_env(self) -> bool:
        return os.environ.get("NEXUS_NO_DESKTOP_NOTIFY") == "1"  # set by the test suite

    def send(self, title: str, body: str = "", urgency: str = "normal") -> bool:
        if self.disabled_by_env:
            return False
        title, body = " ".join(title.split())[:120], body.strip()[:400]
        if self._bin:
            cmd = [self._bin, "-a", "NEXUS", "-u", urgency]
            if self.icon_path:
                cmd += ["-i", self.icon_path]
            try:
                subprocess.Popen(cmd + ["--", title, body], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
                return True
            except OSError as e:
                log.info("notify-send failed: %s", type(e).__name__)
        if self.fallback:
            self.fallback(title, body)
            return True
        return False


def _minutes_until(when: datetime, now: datetime) -> int:
    return max(1, math.ceil((when - now).total_seconds() / 60))


def due_reminders(events, tasks, now: datetime, lead_min: int, already: set) -> list[tuple[tuple, str, str]]:
    """(key, title, body) for timed events starting and open tasks falling due within the next lead_min
    minutes, skipping keys in `already`. Pure function, so it's easy to test."""
    horizon = now + timedelta(minutes=lead_min)
    out = []
    for e in events:
        if e.all_day or not e.start or e.status == "cancelled" or not (now < e.start <= horizon):
            continue
        key = ("event", e.id, e.start.isoformat())
        if key in already:
            continue
        when = f"{e.start:%H:%M}" + (f"–{e.end:%H:%M}" if e.end else "")
        extra = " · ".join(x for x in (e.location, "Video call" if e.meeting_link else "") if x)
        out.append((key, f"In {_minutes_until(e.start, now)} min: {e.title}", when + (f" · {extra}" if extra else "")))
    for t in tasks:
        if t.completed or not t.due or not (now < t.due <= horizon):
            continue
        key = ("task", t.id, t.due.isoformat())
        if key in already:
            continue
        out.append((key, f"Task due in {_minutes_until(t.due, now)} min: {t.title}",
                    f"Due {t.due:%H:%M} · {t.priority.title()} priority"))
    return out


class Reminders(QObject):
    """Checks every 30 seconds while NEXUS runs (window open or in the tray)."""

    def __init__(self, core, notifier: DesktopNotifier, parent=None):
        super().__init__(parent)
        self.core, self.notifier = core, notifier
        self._sent: set = set()
        self.timer = QTimer(self)
        self.timer.setInterval(30_000)
        self.timer.timeout.connect(self.check)
        self.timer.start()

    def check(self, now: Optional[datetime] = None) -> int:
        s = self.core.repos.settings
        if not s.get_bool("desktop_notifications"):
            return 0
        try:
            lead = max(1, min(240, int(s.get("reminder_minutes") or 10)))
        except ValueError:
            lead = 10
        emails, events, tasks = self.core.snapshot()
        sent = 0
        for key, title, body in due_reminders(events, tasks, now or datetime.now(), lead, self._sent):
            self._sent.add(key)
            if self.notifier.send(title, body):
                sent += 1
        return sent
