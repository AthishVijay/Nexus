"""Reusable glass widgets."""
from __future__ import annotations

from PySide6.QtCore import (QEasingCurve, QPoint, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Property, Signal)
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
                               QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from ..theme import C
from .icons import icon, pixmap


def label(text: str = "", role: str = "", wrap: bool = False, selectable: bool = False) -> QLabel:
    lb = QLabel(text)
    lb.setTextFormat(Qt.PlainText)  # text often comes from emails/events: never interpret it as HTML
    if role:
        lb.setProperty("role", role)
    lb.setWordWrap(wrap)
    if selectable:
        lb.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
    return lb


def button(text: str, kind: str = "", icon_name: str = "", icon_color: str | None = None,
           checkable: bool = False) -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setProperty("kind", kind)
    if icon_name:
        col = icon_color or ("#FFFFFF" if kind == "primary" else C["text2"])
        b.setIcon(icon(icon_name, col, 16))
        b.setIconSize(QSize(16, 16))
    b.setCursor(Qt.PointingHandCursor)
    b.setCheckable(checkable)
    return b


def tool(icon_name: str, tip: str, color: str = C["text2"], size: int = 18) -> QToolButton:
    t = QToolButton()
    t.setIcon(icon(icon_name, color, size))
    t.setIconSize(QSize(size, size))
    t.setToolTip(tip)
    t.setCursor(Qt.PointingHandCursor)
    return t


def icon_label(name: str, color: str = C["text2"], size: int = 16) -> QLabel:
    lb = QLabel()
    lb.setPixmap(pixmap(name, color, size))
    lb.setFixedSize(size, size)
    return lb


def hline() -> QFrame:
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background: {C['border']}; border: none;")
    return f


class GlassPanel(QFrame):
    """Rounded translucent panel: vertical gradient fill, hairline border with a lit top edge."""

    def __init__(self, parent=None, radius: int = 14, elevated: bool = False, padding: int = 18,
                 shadow: bool = True, accent: QColor | None = None):
        super().__init__(parent)
        self.radius = radius
        self.elevated = elevated
        self.accent = accent
        self.setAttribute(Qt.WA_StyledBackground, False)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(padding, padding, padding, padding)
        self.lay.setSpacing(12)
        if shadow:
            eff = QGraphicsDropShadowEffect(self)
            eff.setBlurRadius(32)
            eff.setOffset(0, 8)
            eff.setColor(QColor(0, 0, 0, 90))
            self.setGraphicsEffect(eff)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, self.radius, self.radius)
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        if self.elevated:
            g.setColorAt(0, QColor(28, 58, 92, 235))
            g.setColorAt(1, QColor(18, 40, 66, 235))
        else:
            g.setColorAt(0, QColor(20, 44, 72, 215))
            g.setColorAt(1, QColor(14, 32, 53, 215))
        p.fillPath(path, QBrush(g))
        if self.accent is not None:
            glow = QLinearGradient(r.topLeft(), r.topRight())
            a = QColor(self.accent)
            a.setAlpha(46)
            glow.setColorAt(0, a)
            a2 = QColor(self.accent)
            a2.setAlpha(0)
            glow.setColorAt(0.7, a2)
            p.fillPath(path, QBrush(glow))
        border = QLinearGradient(r.topLeft(), r.bottomLeft())
        border.setColorAt(0, QColor(89, 167, 255, 85))
        border.setColorAt(0.25, QColor(40, 70, 99, 200))
        border.setColorAt(1, QColor(40, 70, 99, 140))
        p.setPen(QPen(QBrush(border), 1))
        p.drawPath(path)


class SectionHeader(QWidget):
    def __init__(self, title: str, icon_name: str = "", subtitle: str = "", parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        if icon_name:
            lay.addWidget(icon_label(icon_name, C["electric"], 16))
        t = label(title, "h3")
        lay.addWidget(t)
        self.sub = label(subtitle, "faint")
        lay.addWidget(self.sub)
        lay.addStretch(1)
        self.right = QHBoxLayout()
        self.right.setSpacing(6)
        lay.addLayout(self.right)

    def add_right(self, w: QWidget):
        self.right.addWidget(w)


class Badge(QLabel):
    def __init__(self, text: str, color: str = C["electric"], filled: bool = False, parent=None):
        super().__init__(text, parent)
        q = QColor(color)
        bg = f"rgba({q.red()},{q.green()},{q.blue()},{0.9 if filled else 0.13})"
        fg = C["bg"] if filled else color
        self.setStyleSheet(f"background:{bg}; color:{fg}; border-radius:5px; padding:2px 7px;"
                           f" font-size:11px; font-weight:600;")
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Maximum)


class Dot(QWidget):
    def __init__(self, color: str, size: int = 8, glow: bool = False, parent=None):
        super().__init__(parent)
        self.color, self.size_, self.glow = QColor(color), size, glow
        pad = 4 if glow else 0
        self.setFixedSize(size + pad * 2, size + pad * 2)

    def set_color(self, color: str):
        self.color = QColor(color)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = self.rect().center()
        if self.glow:
            g = QColor(self.color)
            g.setAlpha(60)
            p.setBrush(g)
            p.setPen(Qt.NoPen)
            p.drawEllipse(c, self.size_ / 2 + 3, self.size_ / 2 + 3)
        p.setBrush(self.color)
        p.setPen(Qt.NoPen)
        p.drawEllipse(c, self.size_ / 2, self.size_ / 2)


class Avatar(QWidget):
    PALETTE = ["#368BFF", "#45D6A0", "#B49BFF", "#FFBE69", "#77D9FF", "#FF6F83", "#59A7FF"]

    def __init__(self, name: str, size: int = 34, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.set_name(name)

    def set_name(self, name: str):
        parts = [p for p in (name or "?").replace("@", " ").replace(".", " ").split() if p[:1].isalnum()]
        self.initials = ("".join(p[0] for p in parts[:2]) or "?").upper()
        self.color = QColor(self.PALETTE[sum(map(ord, name or "?")) % len(self.PALETTE)])
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        bg = QColor(self.color)
        bg.setAlpha(46)
        p.setBrush(bg)
        border = QColor(self.color)
        border.setAlpha(120)
        p.setPen(QPen(border, 1))
        p.drawEllipse(r)
        f = QFont(self.font())
        f.setPixelSize(int(self.height() * 0.36))
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(self.color.lighter(130))
        p.drawText(r, Qt.AlignCenter, self.initials)


class EmptyState(QWidget):
    action = Signal()

    def __init__(self, icon_name: str, title: str, text: str, action_text: str = "", parent=None, compact=False):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 18 if compact else 36, 16, 18 if compact else 36)
        lay.setSpacing(8)
        lay.setAlignment(Qt.AlignVCenter)
        ring = _IconRing(icon_name, 40 if compact else 56)
        lay.addWidget(ring, 0, Qt.AlignHCenter)
        lay.addSpacing(4)
        self.title = label(title, "h3")
        self.title.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.title)
        self.text = label(text, "muted", wrap=True)
        self.text.setAlignment(Qt.AlignCenter)
        self.text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        side = QHBoxLayout()
        side.addStretch(0)
        side.addWidget(self.text, 1)
        side.addStretch(0)
        lay.addLayout(side)
        self.btn = None
        if action_text:
            lay.addSpacing(6)
            self.btn = button(action_text, "primary")
            self.btn.clicked.connect(self.action.emit)
            lay.addWidget(self.btn, 0, Qt.AlignHCenter)


class _IconRing(QWidget):
    def __init__(self, icon_name: str, size: int):
        super().__init__()
        self.icon_name, self.s = icon_name, size
        self.setFixedSize(size, size)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor(54, 139, 255, 60))
        g.setColorAt(1, QColor(119, 217, 255, 20))
        p.setBrush(g)
        p.setPen(QPen(QColor(89, 167, 255, 90), 1))
        p.drawEllipse(r)
        isz = int(self.s * 0.44)
        pm = pixmap(self.icon_name, C["cyan"], isz)
        p.drawPixmap(int((self.s - isz) / 2), int((self.s - isz) / 2), pm)


class StatCard(GlassPanel):
    clicked = Signal()

    def __init__(self, title: str, icon_name: str, accent: str, parent=None):
        super().__init__(parent, radius=14, padding=16, accent=QColor(accent))
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(118)
        top = QHBoxLayout()
        top.setSpacing(8)
        chip = QLabel()
        chip.setPixmap(pixmap(icon_name, accent, 16))
        chip.setFixedSize(30, 30)
        chip.setAlignment(Qt.AlignCenter)
        q = QColor(accent)
        chip.setStyleSheet(f"background: rgba({q.red()},{q.green()},{q.blue()},0.14); border-radius: 8px;")
        top.addWidget(chip)
        top.addWidget(label(title, "muted"))
        top.addStretch(1)
        self.lay.addLayout(top)
        self.value = label("—", "stat")
        self.lay.addWidget(self.value)
        self.caption = label("", "faint")
        self.lay.addWidget(self.caption)

    def set(self, value, caption: str = ""):
        self.value.setText(str(value))
        self.caption.setText(caption)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(e)


class Toast(QFrame):
    COLORS = {"info": C["electric"], "success": C["success"], "warning": C["warning"], "error": C["danger"]}
    ICONS = {"info": "alert", "success": "check-circle", "warning": "alert", "error": "alert"}

    def __init__(self, parent: QWidget, text: str, kind: str = "info"):
        super().__init__(parent)
        color = self.COLORS.get(kind, C["electric"])
        self.setStyleSheet(f"QFrame{{background:#13304F; border:1px solid {color}55; border-radius:10px;}}"
                           f"QLabel{{color:{C['text']}; border:none;}}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 10, 10)
        lay.setSpacing(10)
        lay.addWidget(icon_label(self.ICONS.get(kind, "alert"), color, 16))
        t = QLabel(text)
        t.setTextFormat(Qt.PlainText)
        t.setWordWrap(True)
        t.setMaximumWidth(420)
        lay.addWidget(t, 1)
        x = tool("x", "Dismiss", C["muted"], 14)
        x.clicked.connect(self.close_now)
        lay.addWidget(x)
        eff = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(eff)
        self.anim = QPropertyAnimation(eff, b"opacity", self)
        self.anim.setDuration(220)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.adjustSize()
        self.anim.start()
        QTimer.singleShot(5200 if kind != "error" else 8000, self.close_now)

    def close_now(self):
        try:
            self.anim.stop()
            self.anim.setStartValue(self.graphicsEffect().opacity())
            self.anim.setEndValue(0.0)
            self.anim.finished.connect(self.deleteLater)
            self.anim.start()
        except RuntimeError:
            pass


class Spinner(QWidget):
    def __init__(self, size: int = 16, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def start(self):
        self._timer.start(16)
        self.show()

    def stop(self):
        self._timer.stop()
        self.hide()

    def _tick(self):
        self._angle = (self._angle + 6) % 360
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setPen(QPen(QColor(40, 70, 99), 2))
        p.drawEllipse(r)
        pen = QPen(QColor(C["electric"]), 2)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawArc(r, -self._angle * 16, 100 * 16)


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())
