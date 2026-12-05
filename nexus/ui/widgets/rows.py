"""Row widgets for emails, events, tasks and timeline items."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ...database.models import Email, Event, Task, PRIORITY_LABELS
from ..theme import C, CATEGORY_COLORS, PRIORITY_COLORS
from .common import Avatar, Badge, Dot, icon_label, label, tool


def rel_date(dt: datetime | None) -> str:
    if not dt:
        return ""
    now = datetime.now()
    if dt.date() == now.date():
        return dt.strftime("%H:%M")
    delta = (now.date() - dt.date()).days
    if delta == 1:
        return "Yesterday"
    if 0 < delta < 7:
        return dt.strftime("%a")
    if dt.year == now.year:
        return dt.strftime("%d %b")
    return dt.strftime("%d %b %Y")


def event_time(e: Event) -> str:
    if not e.start:
        return ""
    if e.all_day:
        days = ((e.end or e.start) - e.start).days
        return "All day" if days <= 1 else f"All day · {days} days"
    s = e.start.strftime("%H:%M")
    return f"{s} – {e.end.strftime('%H:%M')}" if e.end else s


def due_text(t: Task) -> tuple[str, str]:
    if not t.due:
        return "", C["muted"]
    now = datetime.now()
    if t.completed:
        return t.due.strftime("%d %b"), C["muted"]
    if t.overdue:
        days = (now.date() - t.due.date()).days
        return ("Overdue · " + (t.due.strftime("%H:%M") if days == 0 else f"{days}d")), C["danger"]
    if t.due.date() == now.date():
        return f"Today {t.due:%H:%M}", C["warning"]
    if (t.due.date() - now.date()).days == 1:
        return f"Tomorrow {t.due:%H:%M}", C["electric"]
    return t.due.strftime("%a %d %b"), C["text2"]


class _Row(QFrame):
    clicked = Signal(object)

    def __init__(self, ref, hover=True):
        super().__init__()
        self.ref = ref
        self.setObjectName("Row")
        if hover:
            self.setCursor(Qt.PointingHandCursor)
            self.setStyleSheet("#Row{border-radius:10px; background:transparent;}"
                               "#Row:hover{background: rgba(54,139,255,0.07);}")

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit(self.ref)
        super().mouseReleaseEvent(e)


class EmailRow(_Row):
    def __init__(self, e: Email, compact: bool = False):
        super().__init__(e)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 9, 10, 9)
        lay.setSpacing(12)
        unread = Dot(C["electric"] if e.unread else "transparent", 7)
        lay.addWidget(unread, 0, Qt.AlignVCenter)
        lay.addWidget(Avatar(e.sender_display, 32 if compact else 36), 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(6)
        s = label(e.sender_display)
        s.setStyleSheet(f"font-weight:{600 if e.unread else 500}; font-size:13px;")
        top.addWidget(s)
        if e.important:
            top.addWidget(icon_label("flag", C["warning"], 12))
        top.addStretch(1)
        d = label(rel_date(e.received), "faint")
        top.addWidget(d)
        col.addLayout(top)
        subj = QLabel(e.subject)
        subj.setStyleSheet(f"color:{C['text'] if e.unread else C['text2']}; font-size:13px;"
                           f" font-weight:{600 if e.unread else 400};")
        subj.setTextFormat(Qt.PlainText)
        subj.setMinimumWidth(10)
        subj.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        col.addWidget(subj)
        if not compact:
            bottom = QHBoxLayout()
            bottom.setSpacing(8)
            prev = QLabel(e.snippet)
            prev.setTextFormat(Qt.PlainText)
            prev.setStyleSheet(f"color:{C['muted']}; font-size:12px;")
            prev.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            bottom.addWidget(prev, 1)
            bottom.addWidget(Badge(e.category, CATEGORY_COLORS.get(e.category, C["text2"])))
            col.addLayout(bottom)
        lay.addLayout(col, 1)


class EventRow(_Row):
    def __init__(self, e: Event, show_date: bool = False, now: datetime | None = None):
        super().__init__(e)
        now = now or datetime.now()
        past = bool(e.end and e.end < now and not e.all_day) or bool(e.all_day and e.end and e.end.date() <= now.date())
        live = bool(e.start and e.end and e.start <= now < e.end and not e.all_day)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 9, 10, 9)
        lay.setSpacing(12)
        bar = QFrame()
        bar.setFixedWidth(3)
        color = C["muted"] if past else (C["success"] if live else C["blue"])
        bar.setStyleSheet(f"background:{color}; border-radius:1px;")
        lay.addWidget(bar)
        tcol = QVBoxLayout()
        tcol.setSpacing(1)
        if show_date and e.start:
            dl = label(e.start.strftime("%a %d %b"), "faint")
            tcol.addWidget(dl)
        tl = label(event_time(e))
        tl.setStyleSheet(f"font-family:'JetBrainsMono Nerd Font'; font-size:11.5px; color:{C['text2'] if not past else C['muted']};")
        tcol.addWidget(tl)
        w = QWidget()
        w.setLayout(tcol)
        w.setFixedWidth(112)
        lay.addWidget(w)
        col = QVBoxLayout()
        col.setSpacing(3)
        top = QHBoxLayout()
        title = label(e.title)
        title.setStyleSheet(f"font-weight:600; font-size:13.5px; color:{C['muted'] if past else C['text']};"
                            + ("text-decoration: line-through;" if past else ""))
        title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        top.addWidget(title, 1)
        if live:
            top.addWidget(Badge("Now", C["success"]))
        elif past:
            top.addWidget(Badge("Done", C["muted"]))
        col.addLayout(top)
        meta = QHBoxLayout()
        meta.setSpacing(6)
        if e.location:
            meta.addWidget(icon_label("map-pin", C["muted"], 12))
            loc = label(e.location, "faint")
            loc.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            meta.addWidget(loc, 1)
        if e.meeting_link:
            meta.addWidget(icon_label("video", C["cyan"], 12))
            meta.addWidget(label("Video call", "faint"))
        if not e.location and not e.meeting_link:
            meta.addWidget(label(f"Google Calendar · {e.calendar}", "faint"))
        meta.addStretch(0)
        col.addLayout(meta)
        lay.addLayout(col, 1)


class TaskRow(_Row):
    toggled = Signal(object, bool)
    edit = Signal(object)
    delete = Signal(object)

    def __init__(self, t: Task, actions: bool = True):
        super().__init__(t)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 6, 8)
        lay.setSpacing(12)
        cb = QCheckBox()
        cb.setChecked(t.completed)
        cb.setCursor(Qt.PointingHandCursor)
        cb.setToolTip("Mark complete" if not t.completed else "Mark not complete")
        cb.toggled.connect(lambda v: self.toggled.emit(t, v))
        lay.addWidget(cb, 0, Qt.AlignVCenter)
        col = QVBoxLayout()
        col.setSpacing(2)
        title = label(t.title)
        title.setStyleSheet(f"font-size:13.5px; font-weight:500; color:{C['muted'] if t.completed else C['text']};"
                            + ("text-decoration: line-through;" if t.completed else ""))
        title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        col.addWidget(title)
        meta = QHBoxLayout()
        meta.setSpacing(8)
        pc = PRIORITY_COLORS[t.priority]
        meta.addWidget(Dot(pc, 7))
        meta.addWidget(label(PRIORITY_LABELS[t.priority], "faint"))
        txt, col_ = due_text(t)
        if txt:
            meta.addWidget(icon_label("clock", col_, 12))
            dl = label(txt)
            dl.setStyleSheet(f"color:{col_}; font-size:12px;")
            meta.addWidget(dl)
        if t.source == "email-suggestion":
            meta.addWidget(Badge("from email", C["cyan"]))
        if t.description:
            d = label(t.description.splitlines()[0][:80], "faint")
            d.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            meta.addWidget(d, 1)
        meta.addStretch(1)
        col.addLayout(meta)
        lay.addLayout(col, 1)
        if actions:
            e = tool("edit", "Edit task", C["muted"], 15)
            e.clicked.connect(lambda: self.edit.emit(t))
            d = tool("trash", "Delete task", C["muted"], 15)
            d.clicked.connect(lambda: self.delete.emit(t))
            lay.addWidget(e)
            lay.addWidget(d)


class TimelineRow(_Row):
    KIND = {"event": ("calendar", C["blue"]), "email": ("mail", C["cyan"]), "task": ("tasks", C["warning"])}

    def __init__(self, item, last: bool = False, now: datetime | None = None, time_text: str | None = None):
        super().__init__(item.ref)
        now = now or datetime.now()
        self.item, self.last = item, last
        end = item.end or item.when
        self.past = (end < now) if not item.all_day else False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 6, 10, 6)
        lay.setSpacing(12)
        t = label(time_text or ("All day" if item.all_day else item.when.strftime("%H:%M")))
        t.setFixedWidth(52)
        t.setAlignment(Qt.AlignRight | Qt.AlignTop)
        t.setStyleSheet(f"font-family:'JetBrainsMono Nerd Font'; font-size:12px; color:{C['muted'] if self.past else C['text2']}; padding-top:2px;")
        lay.addWidget(t)
        self.rail = _Rail(self.KIND[item.kind][1], self.past, last)
        lay.addWidget(self.rail)
        col = QVBoxLayout()
        col.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(icon_label(self.KIND[item.kind][0], self.KIND[item.kind][1] if not self.past else C["muted"], 13))
        ti = label(item.title)
        ti.setStyleSheet(f"font-size:13px; font-weight:600; color:{C['muted'] if self.past else C['text']};")
        ti.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        top.addWidget(ti, 1)
        col.addLayout(top)
        sub = label(item.subtitle, "faint")
        sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        col.addWidget(sub)
        lay.addLayout(col, 1)


class _Rail(QWidget):
    def __init__(self, color: str, past: bool, last: bool):
        super().__init__()
        self.color, self.past, self.last = QColor(color), past, last
        self.setFixedWidth(14)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx = self.width() / 2
        if not self.last:
            p.setPen(QPen(QColor(40, 70, 99), 1.5))
            p.drawLine(int(cx), 16, int(cx), self.height() + 8)
        c = QColor(C["muted"]) if self.past else self.color
        if not self.past:
            g = QColor(c)
            g.setAlpha(55)
            p.setPen(Qt.NoPen)
            p.setBrush(g)
            p.drawEllipse(QRectF(cx - 7, 3, 14, 14))
        p.setPen(QPen(c, 2))
        p.setBrush(QColor(C["bg2"]) if self.past else c)
        p.drawEllipse(QRectF(cx - 4, 6, 8, 8))
