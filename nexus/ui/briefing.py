"""Daily Briefing page."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, QTime, QTimer, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QTimeEdit, QVBoxLayout

from .dashboard import greeting
from .theme import C
from .widgets.common import EmptyState, GlassPanel, SectionHeader, Spinner, button, clear_layout, label
from .widgets.page import Page
from .widgets.rows import EmailRow, EventRow, TaskRow, TimelineRow


class BriefingPage(Page):
    go = Signal(str)
    open_email = Signal(object)
    open_event = Signal(object)

    def __init__(self, core):
        super().__init__("Good morning", "Your day at a glance.", eyebrow="Daily briefing")
        self.core = core
        self._last_auto = None
        tl = label("Briefing time", "faint")
        self.add_action(tl)
        self.time_edit = QTimeEdit()
        self.time_edit.setDisplayFormat("HH:mm")
        h, m = (core.repos.settings.get("briefing_time") or "08:00").split(":")
        self.time_edit.setTime(QTime(int(h), int(m)))
        self.time_edit.timeChanged.connect(lambda t: core.repos.settings.set("briefing_time", t.toString("HH:mm")))
        self.time_edit.setToolTip("While NEXUS is open, the briefing refreshes itself at this time each day.")
        self.add_action(self.time_edit)
        self.refresh_btn = button("Refresh briefing", "primary", "refresh")
        self.refresh_btn.clicked.connect(self.regenerate)
        self.add_action(self.refresh_btn)

        self.generated = label("", "faint")
        self.body_lay.addWidget(self.generated)

        self.p_ai = GlassPanel(elevated=True, padding=22, accent=None)
        h = SectionHeader("AI summary", "sparkle")
        self.p_ai.lay.addWidget(h)
        self.ai_box = QVBoxLayout()
        self.p_ai.lay.addLayout(self.ai_box)
        self.body_lay.addWidget(self.p_ai)

        grid = QGridLayout()
        grid.setSpacing(18)
        self.p_sched = self._panel("Today's schedule", "calendar")
        self.p_mail = self._panel("Important emails", "mail")
        self.p_prio = self._panel("Priorities", "flag")
        self.p_up = self._panel("Upcoming", "clock")
        grid.addWidget(self.p_sched, 0, 0)
        grid.addWidget(self.p_mail, 0, 1)
        grid.addWidget(self.p_prio, 1, 0)
        grid.addWidget(self.p_up, 1, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.body_lay.addLayout(grid)
        self.body_lay.addStretch(1)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._check_schedule)
        self.timer.start(30_000)

    def _panel(self, title, ic):
        p = GlassPanel(padding=18)
        p.header = SectionHeader(title, ic)
        p.lay.addWidget(p.header)
        p.content = QVBoxLayout()
        p.content.setSpacing(2)
        p.lay.addLayout(p.content)
        p.lay.addStretch(1)
        p.setMinimumHeight(200)
        return p

    def _check_schedule(self):
        hhmm = datetime.now().strftime("%H:%M")
        today = datetime.now().date()
        if hhmm == self.core.repos.settings.get("briefing_time") and self._last_auto != today:
            self._last_auto = today
            self.regenerate()
            if self.core.repos.settings.get_bool("notifications"):
                self.core.toast.emit("Your daily briefing is ready.", "info")
            self.core.notify("Your daily briefing is ready", " ".join(self.core.briefing().insight[:3]))

    def regenerate(self):
        from ..integrations.base import ConnectionState
        if self.core.state == ConnectionState.CONNECTED:
            self.core.sync(force_ai=True)  # the summary is rewritten once, after fresh data arrives
        else:
            self.core.sync()  # connects first if possible; meanwhile summarize what's cached
            self.core.refresh_ai_summary()
        self.refresh()

    def refresh(self):
        core = self.core
        now = datetime.now()
        b = core.briefing()
        name = core.repos.settings.get("user_name").strip()
        g = greeting(now).rstrip(".")
        self.title.setText(f"{g}, {name}" if name else g)
        self.subtitle.setText(f"Your day at a glance · {now:%A %d %B}")
        last = core.last_sync()
        self.generated.setText(f"Built {b.generated:%H:%M} from data synced {last:%d %b %H:%M}" if last
                               else f"Built {b.generated:%H:%M} from local tasks only (no account data synced yet)")

        clear_layout(self.ai_box)
        if b.ai_summary:
            self.ai_box.addWidget(label(b.ai_summary, "", wrap=True, selectable=True))
        else:
            for line in b.insight:
                self.ai_box.addWidget(label("•  " + line, "muted", wrap=True))
            if not core.provider.configured:
                row = QHBoxLayout()
                row.addWidget(label("Summary built from your data without AI. Add a Claude API key for a written briefing.",
                                    "faint", wrap=True), 1)
                eb = button("Set up AI", "ghost", "sparkle", C["cyan"])
                eb.clicked.connect(lambda: self.go.emit("settings"))
                row.addWidget(eb)
                self.ai_box.addLayout(row)

        clear_layout(self.p_sched.content)
        if b.schedule:
            for e in b.schedule:
                r = EventRow(e, now=now)
                r.clicked.connect(self.open_event.emit)
                self.p_sched.content.addWidget(r)
        else:
            self.p_sched.content.addWidget(EmptyState("calendar", "Open schedule",
                                                      "No calendar events today." if core.events or core.has_credentials()
                                                      else "Connect Google Calendar to see your schedule.", compact=True))
        clear_layout(self.p_mail.content)
        if b.important_emails:
            for m in b.important_emails:
                r = EmailRow(m, compact=True)
                r.clicked.connect(self.open_email.emit)
                self.p_mail.content.addWidget(r)
        else:
            self.p_mail.content.addWidget(EmptyState("mail", "Nothing pressing",
                                                     "No important unread emails." if core.emails
                                                     else "Connect Gmail to see important messages.", compact=True))
        clear_layout(self.p_prio.content)
        if b.priorities:
            for t in b.priorities:
                r = TaskRow(t, actions=False)
                r.toggled.connect(lambda t, v: (core.tasks.toggle(t.id, v), core.tasks_changed.emit()))
                self.p_prio.content.addWidget(r)
        else:
            es = EmptyState("check-circle", "No urgent priorities", "Nothing overdue, due today or marked high priority.",
                            compact=True)
            self.p_prio.content.addWidget(es)
        clear_layout(self.p_up.content)
        if b.upcoming:
            for i, it in enumerate(b.upcoming):
                row = TimelineRow(it, last=i == len(b.upcoming) - 1, now=now, time_text=it.when.strftime("%a %d"))
                self.p_up.content.addWidget(row)
        else:
            self.p_up.content.addWidget(EmptyState("clock", "Clear week ahead",
                                                   "No events or deadlines in the next 7 days.", compact=True))
