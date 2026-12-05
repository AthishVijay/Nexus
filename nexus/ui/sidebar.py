"""Persistent left navigation."""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from .. import TAGLINE
from ..integrations.base import ConnectionState
from .theme import C
from .widgets.common import Avatar, Dot, Spinner, label, tool
from .widgets.icons import icon

NAV = [
    ("overview", "Overview", "overview"),
    ("inbox", "Inbox", "inbox"),
    ("calendar", "Calendar", "calendar"),
    ("tasks", "Tasks", "tasks"),
    ("briefing", "Daily Briefing", "briefing"),
    ("assistant", "AI Assistant", "assistant"),
    ("settings", "Settings", "settings"),
]

STATE_COLORS = {
    ConnectionState.CONNECTED.value: C["success"],
    ConnectionState.CONNECTING.value: C["electric"],
    ConnectionState.AUTH_REQUIRED.value: C["warning"],
    ConnectionState.DISCONNECTED.value: C["muted"],
    ConnectionState.ERROR.value: C["danger"],
}


class Logo(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(34, 34)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 1, 32, 32)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor("#59A7FF"))
        g.setColorAt(1, QColor("#1F5FC4"))
        path = QPainterPath()
        path.addRoundedRect(r, 9, 9)
        p.fillPath(path, g)
        p.setPen(QPen(QColor(255, 255, 255, 70), 1))
        p.drawPath(path)
        pen = QPen(QColor("#FFFFFF"), 2.6)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        n = QPainterPath()
        n.moveTo(11, 23)
        n.lineTo(11, 11)
        n.lineTo(23, 23)
        n.lineTo(23, 11)
        p.drawPath(n)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#77D9FF"))
        p.drawEllipse(QRectF(24.5, 7.5, 4, 4))


class Sidebar(QFrame):
    navigate = Signal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("Sidebar")
        self.setFixedWidth(236)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 22, 16, 16)
        lay.setSpacing(4)

        brand = QHBoxLayout()
        brand.setSpacing(11)
        brand.addWidget(Logo())
        bcol = QVBoxLayout()
        bcol.setSpacing(0)
        name = label("NEXUS")
        name.setStyleSheet("font-size:16px; font-weight:700; letter-spacing:3px;")
        bcol.addWidget(name)
        bcol.addWidget(label(TAGLINE, "faint"))
        brand.addLayout(bcol)
        brand.addStretch(1)
        lay.addLayout(brand)
        lay.addSpacing(26)
        lay.addWidget(label("WORKSPACE", "eyebrow"))
        lay.addSpacing(6)

        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        for key, text, ic in NAV:
            if key == "settings":
                continue
            b = QPushButton(f"  {text}")
            b.setObjectName("NavButton")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setIcon(icon(ic, C["text2"], 18, active_color=C["electric"]))
            b.setIconSize(QSize(18, 18))
            b.setMinimumHeight(40)
            b.clicked.connect(lambda _=False, k=key: self.navigate.emit(k))
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b)
        lay.addStretch(1)

        # connection status
        status = QFrame()
        status.setStyleSheet(f"QFrame#St{{background: rgba(16,36,58,0.7); border:1px solid #1E3A58; border-radius:10px;}}")
        status.setObjectName("St")
        sl = QVBoxLayout(status)
        sl.setContentsMargins(12, 10, 12, 10)
        sl.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.dot = Dot(C["muted"], 8, glow=True)
        row.addWidget(self.dot)
        self.state_lbl = label("Disconnected")
        self.state_lbl.setStyleSheet("font-size:12.5px; font-weight:600;")
        row.addWidget(self.state_lbl, 1)
        self.spinner = Spinner(14)
        self.spinner.hide()
        row.addWidget(self.spinner)
        sl.addLayout(row)
        self.state_detail = label("Zapier MCP", "faint", wrap=True)
        sl.addWidget(self.state_detail)
        lay.addWidget(status)
        lay.addSpacing(10)

        # profile
        prof = QHBoxLayout()
        prof.setSpacing(10)
        self.avatar = Avatar("N", 32)
        prof.addWidget(self.avatar)
        pcol = QVBoxLayout()
        pcol.setSpacing(0)
        self.name_lbl = label("You")
        self.name_lbl.setStyleSheet("font-size:13px; font-weight:600;")
        self.acct_lbl = label("Not connected", "faint")
        pcol.addWidget(self.name_lbl)
        pcol.addWidget(self.acct_lbl)
        prof.addLayout(pcol, 1)
        self.settings_btn = tool("settings", "Settings", C["text2"], 18)
        self.settings_btn.setCheckable(True)
        self.settings_btn.clicked.connect(lambda: self.navigate.emit("settings"))
        prof.addWidget(self.settings_btn)
        lay.addLayout(prof)

    def select(self, key: str):
        b = self.buttons.get(key)
        if b:
            b.setChecked(True)
        else:
            self.group.setExclusive(False)
            for btn in self.buttons.values():
                btn.setChecked(False)
            self.group.setExclusive(True)
        self.settings_btn.setChecked(key == "settings")

    def set_state(self, state: str, msg: str, busy: bool = False):
        self.dot.set_color(STATE_COLORS.get(state, C["muted"]))
        self.state_lbl.setText(state)
        short = msg if len(msg) < 70 else msg[:67] + "…"
        self.state_detail.setText(short or "Zapier MCP")
        self.state_detail.setToolTip(msg)

    def set_busy(self, busy: bool):
        self.spinner.start() if busy else self.spinner.stop()

    def set_profile(self, name: str, account: str):
        self.name_lbl.setText(name or "You")
        self.acct_lbl.setText(account or "Not connected")
        self.acct_lbl.setToolTip(account)
        self.avatar.set_name(name or account or "N")
