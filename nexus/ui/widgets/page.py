"""Page scaffolding: scrollable page with a consistent header."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from .common import label


class Page(QWidget):
    def __init__(self, title: str, subtitle: str = "", scroll: bool = True, eyebrow: str = ""):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        head = QWidget()
        hl = QHBoxLayout(head)
        hl.setContentsMargins(36, 30, 36, 16)
        hl.setSpacing(12)
        tcol = QVBoxLayout()
        tcol.setSpacing(4)
        if eyebrow:
            self.eyebrow = label(eyebrow.upper(), "eyebrow")
            tcol.addWidget(self.eyebrow)
        self.title = label(title, "h1")
        tcol.addWidget(self.title)
        self.subtitle = label(subtitle, "muted", wrap=True)
        tcol.addWidget(self.subtitle)
        hl.addLayout(tcol, 1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        hl.addLayout(self.actions)
        outer.addWidget(head)

        self.body = QWidget()
        self.body_lay = QVBoxLayout(self.body)
        self.body_lay.setContentsMargins(36, 4, 36, 32)
        self.body_lay.setSpacing(18)
        if scroll:
            sa = QScrollArea()
            sa.setWidgetResizable(True)
            sa.setFrameShape(QScrollArea.NoFrame)
            sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            sa.setWidget(self.body)
            outer.addWidget(sa, 1)
        else:
            outer.addWidget(self.body, 1)

    def add_action(self, w):
        self.actions.addWidget(w)

    def refresh(self):  # overridden
        pass
