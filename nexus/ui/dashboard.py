"""Overview dashboard."""
from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from ..integrations.base import ConnectionState
from ..services.briefing_service import deadlines, unified_timeline
from .theme import C
from .widgets.common import (EmptyState, GlassPanel, SectionHeader, StatCard, button, clear_layout, label)
from .widgets.page import Page
from .widgets.rows import EmailRow, EventRow, TaskRow, TimelineRow


def greeting(now: datetime) -> str:
    h = now.hour
    if 5 <= h < 12:
        return "Good morning."
    if 12 <= h < 17:
        return "Good afternoon."
    if 17 <= h < 22:
        return "Good evening."
    return "Working late."


class ResponsiveGrid(QWidget):
    """Lays out (widget, wide_span) pairs in 3 columns when wide, 1 when narrow."""

    def __init__(self, breakpoint: int = 1080):
        super().__init__()
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(18)
        self.items: list[tuple[QWidget, int]] = []
        self.breakpoint = breakpoint
        self._cols = 0

    def set_items(self, items):
        self.items = items
        self._cols = 0
        self._relayout()

    def _relayout(self):
        cols = 3 if self.width() >= self.breakpoint else 1
        if cols == self._cols:
            return
        self._cols = cols
        for w, _ in self.items:
            self.grid.removeWidget(w)
        r = c = 0
        for w, span in self.items:
            span = min(span, cols)
            if c + span > cols:
                r, c = r + 1, 0
            self.grid.addWidget(w, r, c, 1, span)
            c += span
            if c >= cols:
                r, c = r + 1, 0
        for i in range(3):
            self.grid.setColumnStretch(i, 1 if i < cols else 0)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._relayout()


class Dashboard(Page):
    go = Signal(str)
    open_email = Signal(object)
    open_event = Signal(object)

    def __init__(self, core):
        super().__init__("Good morning.", "", eyebrow=datetime.now().strftime("%A, %d %B %Y"))
        self.core = core
        self.refresh_btn = button("Refresh", "", "refresh")
        self.refresh_btn.clicked.connect(core.sync)
        self.add_action(self.refresh_btn)
        new_task = button("New task", "primary", "plus")
        new_task.clicked.connect(self._new_task)
        self.add_action(new_task)

        self.onboarding = GlassPanel(elevated=True, accent=None, padding=26)
        ol = QHBoxLayout()
        ol.setSpacing(24)
        txt = QVBoxLayout()
        txt.setSpacing(6)
        txt.addWidget(label("CONNECT YOUR WORLD", "eyebrow"))
        txt.addWidget(label("Bring Gmail and Google Calendar into NEXUS", "h2"))
        txt.addWidget(label("NEXUS signs in to Zapier MCP on its own. Your inbox is read-only, and calendar events are only "
                            "added when you confirm one. Tasks work right away, no sign-in needed.",
                            "muted", wrap=True))
        ol.addLayout(txt, 1)
        cbtn = button("Connect Zapier", "primary", "plug")
        cbtn.setMinimumHeight(40)
        cbtn.clicked.connect(lambda: self.go.emit("settings"))
        ol.addWidget(cbtn, 0, Qt.AlignVCenter)
        self.onboarding.lay.addLayout(ol)
        self.body_lay.addWidget(self.onboarding)

        stats = QGridLayout()
        stats.setSpacing(18)
        self.c_unread = StatCard("Unread emails", "mail", C["electric"])
        self.c_events = StatCard("Today's events", "calendar", C["cyan"])
        self.c_tasks = StatCard("Pending tasks", "tasks", C["success"])
        self.c_dead = StatCard("Upcoming deadlines", "flag", C["warning"])
        for i, (card, page) in enumerate([(self.c_unread, "inbox"), (self.c_events, "calendar"),
                                          (self.c_tasks, "tasks"), (self.c_dead, "tasks")]):
            card.clicked.connect(lambda p=page: self.go.emit(p))
            stats.addWidget(card, 0, i)
        self.body_lay.addLayout(stats)

        self.p_timeline = self._panel("Today's timeline", "layers")
        self.p_emails = self._panel("Recent emails", "mail")
        self.p_upcoming = self._panel("Upcoming events", "calendar")
        self.p_tasks = self._panel("Priority tasks", "tasks")
        self.p_insight = self._panel("Daily insight", "sparkle")
        see_inbox = button("Open inbox", "ghost")
        see_inbox.clicked.connect(lambda: self.go.emit("inbox"))
        self.p_emails.header.add_right(see_inbox)
        see_tasks = button("All tasks", "ghost")
        see_tasks.clicked.connect(lambda: self.go.emit("tasks"))
        self.p_tasks.header.add_right(see_tasks)

        self.grid = ResponsiveGrid()
        self.grid.set_items([(self.p_timeline, 2), (self.p_emails, 1),
                             (self.p_upcoming, 1), (self.p_tasks, 1), (self.p_insight, 1)])
        self.body_lay.addWidget(self.grid)
        self.body_lay.addStretch(1)

    def _panel(self, title: str, ic: str) -> GlassPanel:
        p = GlassPanel(padding=18)
        p.header = SectionHeader(title, ic)
        p.lay.addWidget(p.header)
        p.content = QVBoxLayout()
        p.content.setSpacing(2)
        p.lay.addLayout(p.content)
        p.lay.addStretch(1)
        p.setMinimumHeight(240)
        return p

    def _new_task(self):
        from .tasks import TaskDialog
        dlg = TaskDialog(self)
        if dlg.exec():
            self.core.tasks.create(**dlg.values())
            self.core.tasks_changed.emit()

    def refresh(self):
        core = self.core
        now = datetime.now()
        emails, events, tasks = core.snapshot()
        connected = core.state == ConnectionState.CONNECTED
        has_data = bool(emails or events)
        name = core.repos.settings.get("user_name").strip()
        g = greeting(now)
        self.title.setText(g[:-1] + f", {name}." if name else g)
        self.eyebrow.setText(now.strftime("%A, %d %B %Y").upper())
        self.onboarding.setVisible(not core.has_credentials() and not has_data)

        b = core.briefing()
        if has_data or tasks:
            self.subtitle.setText(" ".join(b.insight[:2]))
        else:
            self.subtitle.setText("Your day at a glance, once your accounts are connected.")

        unread = [m for m in emails if m.unread]
        today_events = [e for e in b.schedule]
        pending = [t for t in tasks if not t.completed]
        dls = deadlines(tasks, events)
        src = "cached" if has_data and not connected else ""
        self.c_unread.set(len(unread) if emails or connected else "—",
                          f"of {len(emails)} recent{' · ' + src if src else ''}" if emails else
                          ("Gmail not connected" if not connected else "Inbox zero"))
        self.c_events.set(len(today_events) if events or connected else "—",
                          (f"Next: {next((e.title for e in today_events if e.end and e.end > now), 'none left today')}"
                           if today_events else ("Calendar not connected" if not connected and not events else "Clear schedule")))
        overdue = sum(1 for t in pending if t.overdue)
        self.c_tasks.set(len(pending), f"{overdue} overdue" if overdue else "Nothing overdue")
        self.c_dead.set(len(dls), f"Next: {dls[0].title[:28]} · {dls[0].when:%d %b}" if dls else "Next 14 days")

        # timeline
        clear_layout(self.p_timeline.content)
        items = unified_timeline(now.date(), emails, events, tasks)
        self.p_timeline.header.sub.setText(f"{len(items)} item{'s' if len(items) != 1 else ''}")
        if items:
            for i, it in enumerate(items[:9]):
                row = TimelineRow(it, last=i == min(len(items), 9) - 1, now=now)
                row.clicked.connect(self._open_ref)
                self.p_timeline.content.addWidget(row)
        else:
            msg = ("Nothing scheduled, received or due today." if connected or has_data or tasks
                   else "Connect your calendar and inbox to see your day here.")
            self.p_timeline.content.addWidget(EmptyState("layers", "A quiet day", msg, compact=True))

        # emails
        clear_layout(self.p_emails.content)
        if emails:
            for m in emails[:5]:
                r = EmailRow(m, compact=True)
                r.clicked.connect(self.open_email.emit)
                self.p_emails.content.addWidget(r)
        else:
            es = EmptyState("mail", "No emails yet", "Connect Gmail to see recent messages." if not connected
                            else "No messages match your inbox filter.", compact=True)
            self.p_emails.content.addWidget(es)

        # upcoming
        clear_layout(self.p_upcoming.content)
        upcoming = [e for e in events if e.start and (e.end or e.start) >= now][:5]
        if upcoming:
            for e in upcoming:
                r = EventRow(e, show_date=True, now=now)
                r.clicked.connect(self.open_event.emit)
                self.p_upcoming.content.addWidget(r)
        else:
            self.p_upcoming.content.addWidget(EmptyState(
                "calendar", "Nothing upcoming", "Connect Google Calendar to see events." if not connected and not events
                else "No events in the next 120 days.", compact=True))

        # tasks
        clear_layout(self.p_tasks.content)
        top = b.priorities or pending[:5]
        if top:
            for t in top[:5]:
                r = TaskRow(t, actions=False)
                r.toggled.connect(self._toggle)
                r.clicked.connect(lambda _t: self.go.emit("tasks"))
                self.p_tasks.content.addWidget(r)
        else:
            es = EmptyState("check-circle", "All clear", "No open tasks. Add one to keep track of what matters.",
                            "New task", compact=True)
            es.action.connect(self._new_task)
            self.p_tasks.content.addWidget(es)

        # insight
        clear_layout(self.p_insight.content)
        if b.ai_summary:
            self.p_insight.header.sub.setText("by Claude")
            self.p_insight.content.addWidget(label(b.ai_summary, "", wrap=True, selectable=True))
        elif has_data or tasks:
            self.p_insight.header.sub.setText("from your data")
            for line in b.insight:
                row = QHBoxLayout()
                row.setSpacing(8)
                dot = label("•")
                dot.setStyleSheet(f"color:{C['electric']}; font-size:14px;")
                row.addWidget(dot, 0, Qt.AlignTop)
                row.addWidget(label(line, "muted", wrap=True), 1)
                self.p_insight.content.addLayout(row)
            if not core.provider.configured:
                hint = button("Enable AI summaries", "ghost", "sparkle", C["cyan"])
                hint.clicked.connect(lambda: self.go.emit("settings"))
                self.p_insight.content.addSpacing(6)
                self.p_insight.content.addWidget(hint, 0, Qt.AlignLeft)
        else:
            self.p_insight.content.addWidget(EmptyState("sparkle", "Insights appear here",
                                                        "Once there's something to summarize.", compact=True))

    def _toggle(self, t, done):
        self.core.tasks.toggle(t.id, done)
        self.core.tasks_changed.emit()

    def _open_ref(self, ref):
        from ..database.models import Email, Event
        if isinstance(ref, Email):
            self.open_email.emit(ref)
        elif isinstance(ref, Event):
            self.open_event.emit(ref)
        else:
            self.go.emit("tasks")
