"""AI Assistant page: setup screen when unconfigured, chat when configured."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QPlainTextEdit, QScrollArea, QSizePolicy, QStackedWidget,
                               QVBoxLayout, QWidget)

from .theme import C
from .widgets.common import EmptyState, GlassPanel, Spinner, button, clear_layout, icon_label, label

SUGGESTIONS = [
    "What does my day look like?",
    "Summarize my important emails.",
    "What meetings do I have tomorrow?",
    "Which emails might need a response?",
    "What deadlines are approaching?",
    "What should I prioritize today?",
    "Find the email about my college assignment",
]


class Bubble(QFrame):
    def __init__(self, text: str, mine: bool):
        super().__init__()
        bg = "rgba(54,139,255,0.22)" if mine else "rgba(21,45,71,0.85)"
        border = "rgba(89,167,255,0.45)" if mine else "#284663"
        self.setStyleSheet(f"QFrame{{background:{bg}; border:1px solid {border}; border-radius:12px;}}"
                           "QLabel{border:none; background:transparent;}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lb = label(text, "", wrap=True, selectable=True)
        lb.setTextFormat(Qt.MarkdownText if not mine else Qt.PlainText)
        lay.addWidget(lb)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        self.setMaximumWidth(760)


class ChatInput(QPlainTextEdit):
    submit = Signal()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not (e.modifiers() & Qt.ShiftModifier):
            self.submit.emit()
            return
        super().keyPressEvent(e)


class AssistantPage(QWidget):
    go = Signal(str)

    def __init__(self, core):
        super().__init__()
        self.core = core
        outer = QVBoxLayout(self)
        outer.setContentsMargins(36, 30, 36, 28)
        outer.setSpacing(14)
        head = QHBoxLayout()
        tc = QVBoxLayout()
        tc.setSpacing(4)
        tc.addWidget(label("CLAUDE", "eyebrow"))
        tc.addWidget(label("AI Assistant", "h1"))
        self.sub = label("Ask about your day, inbox, calendar and tasks.", "muted")
        tc.addWidget(self.sub)
        head.addLayout(tc, 1)
        self.clear_btn = button("New chat", "ghost", "refresh")
        self.clear_btn.clicked.connect(self.new_chat)
        head.addWidget(self.clear_btn, 0, Qt.AlignBottom)
        outer.addLayout(head)

        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)

        # setup screen
        setup = QWidget()
        sl = QVBoxLayout(setup)
        sl.setContentsMargins(0, 10, 0, 0)
        card = GlassPanel(elevated=True, padding=30)
        card.setMaximumWidth(720)
        card.lay.setSpacing(14)
        card.lay.addWidget(icon_label("sparkle", C["cyan"], 28))
        card.lay.addWidget(label("Turn on Claude for NEXUS", "h2"))
        card.lay.addWidget(label(
            "The assistant uses the Claude API from Anthropic. A Claude.ai subscription or a Claude Code session "
            "does not give desktop apps API access, so NEXUS needs its own API key.", "muted", wrap=True))
        steps = [
            "Create an API key at platform.claude.com → API keys (usage is billed to that Console account).",
            "Open Settings → AI, choose “Anthropic (Claude API)” and paste the key.",
            "The key is stored in your system keyring, never in files or logs.",
        ]
        for i, s in enumerate(steps, 1):
            row = QHBoxLayout()
            n = label(str(i))
            n.setFixedSize(24, 24)
            n.setAlignment(Qt.AlignCenter)
            n.setStyleSheet(f"background: rgba(54,139,255,0.18); color:{C['electric']}; border-radius:12px; font-weight:600;")
            row.addWidget(n, 0, Qt.AlignTop)
            row.addWidget(label(s, "", wrap=True), 1)
            card.lay.addLayout(row)
        card.lay.addWidget(label("Without AI, everything else in NEXUS keeps working: sync, inbox, calendar, tasks "
                                 "and a briefing built straight from your data.", "faint", wrap=True))
        go = button("Open AI settings", "primary", "key")
        go.clicked.connect(lambda: self.go.emit("settings"))
        card.lay.addWidget(go, 0, Qt.AlignLeft)
        sl.addWidget(card, 0, Qt.AlignHCenter)
        sl.addStretch(1)
        self.stack.addWidget(setup)

        # chat
        chat = QWidget()
        cl = QVBoxLayout(chat)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(12)
        panel = GlassPanel(padding=18, shadow=False)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        holder = QWidget()
        self.msgs = QVBoxLayout(holder)
        self.msgs.setSpacing(12)
        self.msgs.setContentsMargins(0, 0, 8, 0)
        self.scroll.setWidget(holder)
        panel.lay.addWidget(self.scroll)
        cl.addWidget(panel, 1)

        self.chips = QHBoxLayout()
        self.chips.setSpacing(6)
        cl.addLayout(self.chips)

        inp = GlassPanel(padding=10, shadow=False, elevated=True, radius=12)
        il = QHBoxLayout()
        self.input = ChatInput()
        self.input.setPlaceholderText("Ask NEXUS…  (Enter to send, Shift+Enter for a new line)")
        self.input.setFixedHeight(62)
        self.input.setStyleSheet("QPlainTextEdit{background:transparent; border:none;}")
        self.input.submit.connect(self.send)
        il.addWidget(self.input, 1)
        self.spinner = Spinner(18)
        self.spinner.hide()
        il.addWidget(self.spinner)
        self.send_btn = button("Send", "primary", "send")
        self.send_btn.clicked.connect(self.send)
        il.addWidget(self.send_btn, 0, Qt.AlignBottom)
        inp.lay.addLayout(il)
        cl.addWidget(inp)
        self.stack.addWidget(chat)
        self._welcome()

    def _welcome(self):
        clear_layout(self.msgs)
        es = EmptyState("assistant", "How can I help today?",
                        "I can only see data NEXUS has retrieved: recent emails, synced calendar events and your tasks. "
                        "I can't send or change anything.")
        self.msgs.addWidget(es)
        self.msgs.addStretch(1)
        clear_layout(self.chips)
        for s in SUGGESTIONS[:5]:
            b = button(s, "chip")
            b.clicked.connect(lambda _=False, s=s: self.ask(s))
            self.chips.addWidget(b)
        self.chips.addStretch(1)

    def refresh(self):
        configured = self.core.provider.configured
        self.stack.setCurrentIndex(1 if configured else 0)
        self.clear_btn.setVisible(configured)
        if configured:
            n_e, n_v = len(self.core.emails), len(self.core.events)
            self.sub.setText(f"Model: {self.core.provider.model} · context: {n_e} emails, {n_v} events, "
                             f"{len(self.core.repos.tasks.all())} tasks")

    def new_chat(self):
        self.core.assistant.reset()
        self._welcome()

    def ask(self, text: str):
        self.input.setPlainText(text)
        self.send()

    def _add(self, text: str, mine: bool):
        if self.msgs.count() and isinstance(self.msgs.itemAt(0).widget(), EmptyState):
            clear_layout(self.msgs)
            self.msgs.addStretch(1)
            clear_layout(self.chips)
        row = QHBoxLayout()
        b = Bubble(text, mine)
        if mine:
            row.addStretch(1)
            row.addWidget(b)
        else:
            row.addWidget(b)
            row.addStretch(1)
        self.msgs.insertLayout(self.msgs.count() - 1, row)
        QTimer.singleShot(50, lambda: self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum()))

    def send(self):
        q = self.input.toPlainText().strip()
        if not q or not self.send_btn.isEnabled():
            return
        self.input.clear()
        self._add(q, True)
        self.send_btn.setEnabled(False)
        self.spinner.start()
        gen = self.core.assistant.generation

        def done(ans):
            self.spinner.stop()
            self.send_btn.setEnabled(True)
            if gen == self.core.assistant.generation:  # ignore replies to a chat that was cleared
                self._add(ans or "(empty response)", False)

        def fail(e):
            self.spinner.stop()
            self.send_btn.setEnabled(True)
            if gen == self.core.assistant.generation:
                self._add(f"⚠ {e}", False)

        self.core.run(lambda: self.core.assistant.ask(q), done, fail)
