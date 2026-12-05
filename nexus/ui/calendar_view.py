"""Calendar: month, week, day agenda and upcoming list, with an event detail panel."""
from __future__ import annotations

import calendar as pycal
from datetime import date, datetime, timedelta

from PySide6.QtCore import QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QScrollArea, QSizePolicy, QStackedWidget,
                               QVBoxLayout, QWidget)

from ..database.models import Event
from ..services.briefing_service import events_on
from .theme import C
from .widgets.common import (Badge, EmptyState, GlassPanel, button, clear_layout, hline, icon_label, label, tool)
from .widgets.page import Page
from .widgets.rows import EventRow, event_time


def _font(px: float, weight=QFont.Normal, mono=False) -> QFont:
    f = QFont("JetBrainsMono Nerd Font" if mono else "Adwaita Sans")
    f.setPixelSize(int(px))
    f.setWeight(weight)
    return f


class MonthGrid(QWidget):
    day_clicked = Signal(object)
    event_clicked = Signal(object)

    def __init__(self):
        super().__init__()
        self.month = date.today().replace(day=1)
        self.events: list[Event] = []
        self.selected = date.today()
        self._hits: list[tuple[QRectF, object]] = []
        self.setMinimumHeight(520)
        self.setMouseTracking(True)
        self._hover = None

    def set_data(self, month: date, events: list[Event], selected: date):
        self.month, self.events, self.selected = month, events, selected
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self._hits = []
        w, h = self.width(), self.height()
        head = 30
        weeks = pycal.Calendar(firstweekday=0).monthdatescalendar(self.month.year, self.month.month)
        cw, ch = w / 7, (h - head) / len(weeks)
        p.setFont(_font(11, QFont.DemiBold))
        for i, name in enumerate(["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]):
            p.setPen(QColor(C["muted"]))
            p.drawText(QRectF(i * cw + 10, 0, cw, head), Qt.AlignVCenter | Qt.AlignLeft, name)
        today = date.today()
        for r, week in enumerate(weeks):
            for c, d in enumerate(week):
                rect = QRectF(c * cw + 3, head + r * ch + 3, cw - 6, ch - 6)
                in_month = d.month == self.month.month
                path = QPainterPath()
                path.addRoundedRect(rect, 9, 9)
                bg = QColor(16, 36, 58, 150 if in_month else 60)
                if d == self.selected:
                    bg = QColor(54, 139, 255, 46)
                elif self._hover == d:
                    bg = QColor(30, 60, 95, 170)
                p.fillPath(path, bg)
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(89, 167, 255, 150) if d == self.selected else QColor(40, 70, 99, 120), 1))
                p.drawPath(path)
                self._hits.append((rect, d))
                # day number
                num_rect = QRectF(rect.left() + 8, rect.top() + 6, 26, 22)
                if d == today:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(C["blue"]))
                    p.drawRoundedRect(num_rect, 7, 7)
                    p.setPen(QColor("white"))
                else:
                    p.setPen(QColor(C["text"] if in_month else C["muted"]))
                p.setFont(_font(12.5, QFont.DemiBold if d == today else QFont.Normal))
                p.drawText(num_rect, Qt.AlignCenter, str(d.day))
                # events
                evs = events_on(self.events, d)
                y = rect.top() + 32
                max_rows = max(0, int((rect.bottom() - y - 4) // 20))
                shown = evs[:max_rows] if len(evs) <= max_rows else evs[:max(0, max_rows - 1)]
                for e in shown:
                    er = QRectF(rect.left() + 5, y, rect.width() - 10, 18)
                    epath = QPainterPath()
                    epath.addRoundedRect(er, 5, 5)
                    col = QColor(C["blue"])
                    past = (e.end and e.end < datetime.now()) if not e.all_day else d < today
                    col.setAlpha(60 if past else (150 if e.all_day else 70))
                    p.fillPath(epath, col)
                    if not e.all_day:
                        p.fillRect(QRectF(er.left(), er.top() + 3, 2.5, er.height() - 6), QColor(C["electric"]))
                    p.setPen(QColor(C["text"] if not past else C["text2"]))
                    p.setFont(_font(11))
                    txt = e.title if e.all_day else f"{e.start:%H:%M} {e.title}"
                    p.drawText(er.adjusted(7, 0, -4, 0), Qt.AlignVCenter | Qt.AlignLeft,
                               p.fontMetrics().elidedText(txt, Qt.ElideRight, int(er.width() - 12)))
                    self._hits.append((er, e))
                    y += 20
                if len(evs) > len(shown):
                    p.setPen(QColor(C["text2"]))
                    p.setFont(_font(11))
                    p.drawText(QRectF(rect.left() + 8, y, rect.width() - 12, 16), Qt.AlignLeft | Qt.AlignVCenter,
                               f"+{len(evs) - len(shown)} more")

    def _hit(self, pos):
        found = None
        for rect, obj in self._hits:
            if rect.contains(pos):
                found = obj  # later entries (events) override days
        return found

    def mouseMoveEvent(self, e):
        hit = self._hit(e.position())
        d = hit if isinstance(hit, date) else None
        if isinstance(hit, Event):
            self.setCursor(Qt.PointingHandCursor)
        else:
            self.setCursor(Qt.ArrowCursor)
        if d != self._hover and d is not None:
            self._hover = d
            self.update()

    def leaveEvent(self, _):
        self._hover = None
        self.update()

    def mouseReleaseEvent(self, e):
        hit = self._hit(e.position())
        if isinstance(hit, Event):
            self.event_clicked.emit(hit)
        elif isinstance(hit, date):
            self.day_clicked.emit(hit)


class WeekGrid(QWidget):
    event_clicked = Signal(object)
    day_clicked = Signal(object)
    HOUR_H = 52
    LEFT = 56
    HEAD = 54

    def __init__(self):
        super().__init__()
        self.start = date.today()
        self.events: list[Event] = []
        self.selected = date.today()
        self._hits = []
        self.setMinimumHeight(self.HEAD + 24 * self.HOUR_H + 10)

    def set_data(self, start: date, events: list[Event], selected: date):
        self.start, self.events, self.selected = start, events, selected
        allday_rows = max([len([e for e in events_on(events, start + timedelta(days=i)) if e.all_day]) for i in range(7)] + [0])
        self.allday_h = 6 + allday_rows * 22
        self.setMinimumHeight(self.HEAD + self.allday_h + 24 * self.HOUR_H + 10)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self._hits = []
        w = self.width()
        cw = (w - self.LEFT) / 7
        top = self.HEAD + getattr(self, "allday_h", 6)
        today = date.today()
        now = datetime.now()
        # grid
        for hr in range(25):
            y = top + hr * self.HOUR_H
            p.setPen(QPen(QColor(40, 70, 99, 110), 1))
            p.drawLine(int(self.LEFT), int(y), int(w), int(y))
            if hr < 24:
                p.setPen(QColor(C["muted"]))
                p.setFont(_font(10.5, mono=True))
                p.drawText(QRectF(0, y - 7, self.LEFT - 10, 14), Qt.AlignRight | Qt.AlignVCenter, f"{hr:02d}:00")
        for i in range(8):
            x = self.LEFT + i * cw
            p.setPen(QPen(QColor(40, 70, 99, 90), 1))
            p.drawLine(int(x), int(top), int(x), int(top + 24 * self.HOUR_H))
        # timed events
        for i in range(7):
            d = self.start + timedelta(days=i)
            x = self.LEFT + i * cw
            timed = [e for e in events_on(self.events, d) if not e.all_day and e.start]
            timed.sort(key=lambda e: e.start)
            lanes: list[datetime] = []
            placed = []
            for e in timed:
                s = max(e.start, datetime.combine(d, datetime.min.time()))
                en = min(e.end or e.start + timedelta(minutes=30), datetime.combine(d, datetime.max.time()))
                lane = next((k for k, end in enumerate(lanes) if end <= s), None)
                if lane is None:
                    lanes.append(en)
                    lane = len(lanes) - 1
                else:
                    lanes[lane] = en
                placed.append((e, s, en, lane))
            n = max(1, len(lanes))
            for e, s, en, lane in placed:
                y1 = top + (s.hour + s.minute / 60) * self.HOUR_H
                y2 = max(y1 + 20, top + (en.hour + en.minute / 60) * self.HOUR_H)
                lw = (cw - 8) / n
                er = QRectF(x + 4 + lane * lw, y1 + 1, lw - 2, y2 - y1 - 2)
                past = en < now
                path = QPainterPath()
                path.addRoundedRect(er, 6, 6)
                p.fillPath(path, QColor(54, 139, 255, 45 if past else 85))
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(89, 167, 255, 90 if past else 180), 1))
                p.drawPath(path)
                p.fillRect(QRectF(er.left() + 1, er.top() + 4, 3, er.height() - 8), QColor(C["electric"] if not past else C["muted"]))
                p.setPen(QColor(C["text"] if not past else C["text2"]))
                p.setFont(_font(11.5, QFont.DemiBold))
                tr = er.adjusted(9, 3, -4, -2)
                p.drawText(tr, Qt.AlignTop | Qt.AlignLeft | Qt.TextWordWrap,
                           p.fontMetrics().elidedText(e.title, Qt.ElideRight, int(tr.width())))
                if er.height() > 34:
                    p.setFont(_font(10.5, mono=True))
                    p.setPen(QColor(C["text2"]))
                    p.drawText(tr.adjusted(0, 16, 0, 0), Qt.AlignTop | Qt.AlignLeft,
                               p.fontMetrics().elidedText(event_time(e), Qt.ElideRight, int(tr.width())))
                self._hits.append((er, e))
        # now line
        if self.start <= today < self.start + timedelta(days=7):
            i = (today - self.start).days
            y = top + (now.hour + now.minute / 60) * self.HOUR_H
            x = self.LEFT + i * cw
            p.setPen(QPen(QColor(C["danger"]), 1.5))
            p.drawLine(int(x), int(y), int(x + cw), int(y))
            p.setBrush(QColor(C["danger"]))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QRectF(x - 4, y - 4, 8, 8))

        # sticky header + all-day band, painted over the grid at the current scroll offset
        off = max(0, self.visibleRegion().boundingRect().top())
        p.translate(0, off)
        band = QRectF(0, 0, w, top)
        p.fillRect(band, QColor(16, 36, 58))
        p.setPen(QPen(QColor(40, 70, 99), 1))
        p.drawLine(0, int(top) - 1, int(w), int(top) - 1)
        hits_before = len(self._hits)
        for i in range(7):
            d = self.start + timedelta(days=i)
            x = self.LEFT + i * cw
            hr = QRectF(x + 3, 4, cw - 6, self.HEAD - 10)
            if d == today:
                path = QPainterPath()
                path.addRoundedRect(hr, 9, 9)
                p.fillPath(path, QColor(54, 139, 255, 40))
            p.setPen(QColor(C["muted"]))
            p.setFont(_font(11, QFont.DemiBold))
            p.drawText(QRectF(x, 8, cw, 16), Qt.AlignCenter, d.strftime("%a").upper())
            p.setPen(QColor(C["electric"] if d == today else C["text"]))
            p.setFont(_font(17, QFont.DemiBold))
            p.drawText(QRectF(x, 24, cw, 22), Qt.AlignCenter, str(d.day))
            self._hits.append((hr, d))
            # all-day
            ad = [e for e in events_on(self.events, d) if e.all_day]
            for j, e in enumerate(ad):
                er = QRectF(x + 4, self.HEAD + 2 + j * 22, cw - 8, 19)
                path = QPainterPath()
                path.addRoundedRect(er, 5, 5)
                p.fillPath(path, QColor(54, 139, 255, 140))
                p.setPen(QColor(C["text"]))
                p.setFont(_font(11))
                p.drawText(er.adjusted(6, 0, -4, 0), Qt.AlignVCenter,
                           p.fontMetrics().elidedText(e.title, Qt.ElideRight, int(er.width() - 10)))
                self._hits.append((er, e))
        self._hits[hits_before:] = [(r.translated(0, off), o) for r, o in self._hits[hits_before:]]
        p.translate(0, -off)

    def mouseReleaseEvent(self, e):
        for rect, obj in reversed(self._hits):
            if rect.contains(e.position()):
                (self.event_clicked if isinstance(obj, Event) else self.day_clicked).emit(obj)
                return

    def scroll_target(self) -> int:
        return int(self.HEAD + getattr(self, "allday_h", 6) + 7.5 * self.HOUR_H)


class CalendarPage(Page):
    def __init__(self, core):
        super().__init__("Calendar", "", scroll=False, eyebrow="Google Calendar")
        self.core = core
        self.view = "month"
        self.anchor = date.today()
        self.selected = date.today()
        self.current_event: Event | None = None
        rb = button("Refresh", "", "refresh")
        rb.clicked.connect(core.sync)
        self.add_action(rb)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        prev = tool("chevron-left", "Previous", C["text"])
        prev.clicked.connect(lambda: self._step(-1))
        nxt = tool("chevron-right", "Next", C["text"])
        nxt.clicked.connect(lambda: self._step(1))
        today = button("Today", "chip")
        today.clicked.connect(self._today)
        bar.addWidget(prev)
        bar.addWidget(nxt)
        bar.addWidget(today)
        bar.addSpacing(8)
        self.range_lbl = label("", "h2")
        bar.addWidget(self.range_lbl)
        bar.addStretch(1)
        self.vgroup = QButtonGroup(self)
        self.vbtns = {}
        for key, text, ic in [("month", "Month", "grid"), ("week", "Week", "columns"), ("day", "Day", "list"),
                              ("upcoming", "Upcoming", "clock")]:
            b = button(text, "chip", ic, checkable=True)
            b.clicked.connect(lambda _=False, k=key: self.set_view(k))
            self.vgroup.addButton(b)
            self.vbtns[key] = b
            bar.addWidget(b)
        self.vbtns["month"].setChecked(True)
        self.body_lay.addLayout(bar)

        content = QHBoxLayout()
        content.setSpacing(18)
        self.main = GlassPanel(padding=14, shadow=False)
        self.stack = QStackedWidget()
        self.month_grid = MonthGrid()
        self.month_grid.day_clicked.connect(self._select_day)
        self.month_grid.event_clicked.connect(self.show_event)
        self.week_grid = WeekGrid()
        self.week_grid.event_clicked.connect(self.show_event)
        self.week_grid.day_clicked.connect(lambda d: (self._select_day(d), self.set_view("day")))
        self.week_scroll = QScrollArea()
        self.week_scroll.setWidgetResizable(True)
        self.week_scroll.setFrameShape(QFrame.NoFrame)
        self.week_scroll.setWidget(self.week_grid)
        self.week_scroll.verticalScrollBar().valueChanged.connect(lambda _: self.week_grid.update())
        self.day_list = self._list_holder()
        self.up_list = self._list_holder()
        for w in (self.month_grid, self.week_scroll, self.day_list[0], self.up_list[0]):
            self.stack.addWidget(w)
        self.main.lay.addWidget(self.stack)
        content.addWidget(self.main, 1)

        self.side = GlassPanel(padding=20, shadow=False, elevated=True)
        self.side.setFixedWidth(340)
        self.side_lay = QVBoxLayout()
        self.side_lay.setSpacing(10)
        self.side.lay.addLayout(self.side_lay)
        self.side.lay.addStretch(1)
        content.addWidget(self.side)
        self.body_lay.addLayout(content, 1)

    def _list_holder(self):
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 4, 8, 4)
        lay.setSpacing(2)
        sa.setWidget(w)
        return sa, lay

    def set_view(self, v: str):
        self.view = v
        self.vbtns[v].setChecked(True)
        self.stack.setCurrentIndex(["month", "week", "day", "upcoming"].index(v))
        self.refresh()
        if v == "week":
            self.week_scroll.verticalScrollBar().setValue(self.week_grid.scroll_target())

    def _step(self, n: int):
        if self.view == "month":
            m = self.anchor.month - 1 + n
            self.anchor = date(self.anchor.year + m // 12, m % 12 + 1, 1)
        elif self.view == "week":
            self.anchor += timedelta(days=7 * n)
            self.selected = self.anchor
        else:
            self.anchor += timedelta(days=n)
            self.selected = self.anchor
        self.refresh()

    def _today(self):
        self.anchor = self.selected = date.today()
        self.refresh()

    def _select_day(self, d: date):
        self.selected = d
        if self.view == "day":
            self.anchor = d
        self.refresh()

    def refresh(self):
        events = self.core.events
        tzl = self.core.timezone_label()
        last = self.core.repos.sync.get("calendar")["last_success"]
        acct = self.core.accounts.get("calendar", "")
        self.subtitle.setText(" · ".join(x for x in [f"Times shown in {tzl}",
                                                     f"synced {last:%d %b %H:%M}" if last else "not synced yet", acct] if x))
        if self.view == "month":
            m = self.anchor.replace(day=1)
            self.range_lbl.setText(m.strftime("%B %Y"))
            self.month_grid.set_data(m, events, self.selected)
        elif self.view == "week":
            start = self.anchor - timedelta(days=self.anchor.weekday())
            end = start + timedelta(days=6)
            self.range_lbl.setText(f"{start:%d %b} – {end:%d %b %Y}")
            self.week_grid.set_data(start, events, self.selected)
        elif self.view == "day":
            self.range_lbl.setText(self.anchor.strftime("%A, %d %B %Y"))
            self._fill(self.day_list[1], events_on(events, self.anchor), "Nothing scheduled",
                       "No events on this day.", show_date=False)
        else:
            now = datetime.now()
            self.range_lbl.setText("Upcoming")
            ups = [e for e in events if e.start and (e.end or e.start) >= now]
            self._fill(self.up_list[1], ups, "Nothing upcoming", "No upcoming events in the synced window.", show_date=True)
        if self.current_event:
            fresh = next((e for e in events if e.id == self.current_event.id), None)
            self.show_event(fresh) if fresh else self._show_day_side()
        else:
            self._show_day_side()

    def _fill(self, lay, evs, title, msg, show_date):
        clear_layout(lay)
        if not evs:
            if not self.core.events and not self.core.has_credentials():
                es = EmptyState("calendar", "Your calendar lives here", "Connect Zapier to bring in Google Calendar events.",
                                "Connect Zapier")
                es.action.connect(lambda: self.window().navigate("settings"))
            else:
                es = EmptyState("calendar", title, msg)
            lay.addWidget(es)
        else:
            last_day = None
            for e in evs:
                if show_date and e.start and e.start.date() != last_day:
                    last_day = e.start.date()
                    hdr = label(e.start.strftime("%A %d %B").upper(), "eyebrow")
                    hdr.setContentsMargins(8, 12, 0, 4)
                    lay.addWidget(hdr)
                r = EventRow(e)
                r.clicked.connect(self.show_event)
                lay.addWidget(r)
        lay.addStretch(1)

    def _show_day_side(self):
        self.current_event = None
        clear_layout(self.side_lay)
        d = self.selected
        self.side_lay.addWidget(label(d.strftime("%A").upper(), "eyebrow"))
        self.side_lay.addWidget(label(d.strftime("%d %B %Y"), "h2"))
        evs = events_on(self.core.events, d)
        self.side_lay.addWidget(label(f"{len(evs)} event{'s' if len(evs) != 1 else ''}", "faint"))
        self.side_lay.addWidget(hline())
        if not evs:
            self.side_lay.addWidget(EmptyState("calendar", "Free day", "Nothing on the calendar.", compact=True))
        for e in evs:
            r = EventRow(e)
            r.clicked.connect(self.show_event)
            self.side_lay.addWidget(r)
        tasks = [t for t in self.core.repos.tasks.all() if t.due and t.due.date() == d]
        if tasks:
            self.side_lay.addSpacing(8)
            self.side_lay.addWidget(label("TASKS DUE", "eyebrow"))
            for t in tasks:
                row = QHBoxLayout()
                row.addWidget(icon_label("check-circle" if t.completed else "tasks", C["warning"], 13))
                row.addWidget(label(t.title, "muted"), 1)
                self.side_lay.addLayout(row)

    def show_event(self, e: Event | None):
        if e is None:
            return self._show_day_side()
        self.current_event = e
        clear_layout(self.side_lay)
        top = QHBoxLayout()
        back = button("Back to day", "ghost", "chevron-left")
        back.clicked.connect(self._show_day_side)
        top.addWidget(back)
        top.addStretch(1)
        self.side_lay.addLayout(top)
        self.side_lay.addWidget(label(e.title, "h2", wrap=True, selectable=True))
        when = (e.start.strftime("%A %d %B %Y") if e.start else "")
        self.side_lay.addWidget(self._meta("clock", f"{when}\n{event_time(e)}"))
        if e.location:
            self.side_lay.addWidget(self._meta("map-pin", e.location))
        if e.meeting_link:
            mb = button("Join video call", "primary", "video")
            mb.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(e.meeting_link)))
            self.side_lay.addWidget(mb)
        if e.organizer:
            self.side_lay.addWidget(self._meta("user", f"Organizer: {e.organizer}"))
        self.side_lay.addWidget(self._meta("calendar", f"Calendar: {e.calendar}"))
        if e.description:
            self.side_lay.addWidget(hline())
            d = label(e.description[:3000], "muted", wrap=True, selectable=True)
            d.setTextFormat(Qt.PlainText)
            self.side_lay.addWidget(d)
        if e.html_link:
            ob = button("Open in Google Calendar", "ghost", "external")
            ob.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(e.html_link)))
            self.side_lay.addWidget(ob, 0, Qt.AlignLeft)
        if e.start and e.start.date() != self.selected:
            self.selected = e.start.date()

    def _meta(self, ic, text):
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(icon_label(ic, C["electric"], 15), 0, Qt.AlignTop)
        lb = label(text, "", wrap=True, selectable=True)
        lay.addWidget(lb, 1)
        return w

    def open_event(self, e: Event):
        if e.start:
            self.anchor = self.selected = e.start.date()
        self.set_view("day")
        self.show_event(e)
