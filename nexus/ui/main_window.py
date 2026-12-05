"""Main window: sidebar + stacked pages, busy bar and toasts."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QGraphicsOpacityEffect, QHBoxLayout, QMainWindow, QMenu, QProgressBar,
                               QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget)

from .assistant import AssistantPage
from .briefing import BriefingPage
from .calendar_view import CalendarPage
from .dashboard import Dashboard
from .inbox import InboxPage
from .settings import SettingsPage
from .sidebar import NAV, Sidebar
from .tasks import TasksPage
from .widgets.common import Toast


class MainWindow(QMainWindow):
    def __init__(self, core):
        super().__init__()
        self.core = core
        self.setWindowTitle("NEXUS — Personal Command Center")
        self.resize(1440, 900)
        self.setMinimumSize(1080, 680)
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.sidebar = Sidebar()
        lay.addWidget(self.sidebar)
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setFixedHeight(3)
        self.busy.setTextVisible(False)
        self.busy.setVisible(False)
        right.addWidget(self.busy)
        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        lay.addLayout(right, 1)

        self.pages = {
            "overview": Dashboard(core),
            "inbox": InboxPage(core),
            "calendar": CalendarPage(core),
            "tasks": TasksPage(core),
            "briefing": BriefingPage(core),
            "assistant": AssistantPage(core),
            "settings": SettingsPage(core),
        }
        for key, _, _ in NAV:
            self.stack.addWidget(self.pages[key])
        for key in ("overview", "briefing"):
            p = self.pages[key]
            p.go.connect(self.navigate)
            p.open_email.connect(self.open_email)
            p.open_event.connect(self.open_event)
        self.pages["assistant"].go.connect(self._go_ai_settings)
        self.sidebar.navigate.connect(self.navigate)

        core.state_changed.connect(self._on_state)
        core.data_changed.connect(self.refresh_all)
        core.tasks_changed.connect(self.refresh_all)
        core.ai_changed.connect(self.refresh_all)
        core.busy_changed.connect(self._on_busy)
        core.toast.connect(self.show_toast)
        self._toasts: list = []

        for i, (key, _, _) in enumerate(NAV[:6], 1):
            QShortcut(QKeySequence(f"Ctrl+{i}"), self, activated=lambda k=key: self.navigate(k))
        QShortcut(QKeySequence("Ctrl+,"), self, activated=lambda: self.navigate("settings"))
        QShortcut(QKeySequence("Ctrl+R"), self, activated=core.sync)
        QShortcut(QKeySequence("Ctrl+N"), self, activated=lambda: (self.navigate("tasks"), self.pages["tasks"].new_task()))

        self._on_state(core.state.value, core.state_message)
        self.navigate("overview")
        self.refresh_all()
        self._minute = QTimer(self)
        self._minute.timeout.connect(self._tick)
        self._minute.start(60_000)
        self._auto_sync = core.auto_refresh_timer(self)  # every 15 minutes while connected
        self._quitting = False
        self.tray = self._make_tray()

    # ---- tray ----------------------------------------------------------------
    def _make_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        tray = QSystemTrayIcon(QApplication.windowIcon(), self)
        tray.setToolTip("NEXUS")
        menu = QMenu(self)
        for text, slot in (("Open NEXUS", self.show_window), ("Sync now", lambda: self.core.sync()),
                           ("Daily briefing", lambda: (self.show_window(), self.navigate("briefing")))):
            a = QAction(text, menu)
            a.triggered.connect(slot)
            menu.addAction(a)
        menu.addSeparator()
        q = QAction("Quit NEXUS", menu)
        q.triggered.connect(self.quit_app)
        menu.addAction(q)
        tray.setContextMenu(menu)
        tray.activated.connect(self._tray_activated)
        self._tray_menu = menu
        # fall back to tray balloons if notify-send is missing
        self.core.notifier.fallback = lambda t, b: tray.showMessage(t, b, QApplication.windowIcon(), 8000)
        tray.show()
        return tray

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            if self.isVisible() and self.isActiveWindow():
                self.hide()
            else:
                self.show_window()

    def show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        current = self.stack.currentWidget()
        if current is not None:
            current.refresh()

    def quit_app(self):
        self._quitting = True
        if self.tray:
            self.tray.hide()
        QApplication.quit()

    def closeEvent(self, e):
        s = self.core.repos.settings
        if self.tray and not self._quitting and s.get_bool("close_to_tray"):
            e.ignore()
            self.hide()
            if not s.get_bool("tray_hint_shown"):
                s.set("tray_hint_shown", "1")
                self.core.notify("NEXUS is still running",
                                 "It keeps syncing and reminding you from the tray. Right-click the tray icon to quit.")
            return
        super().closeEvent(e)
        self.quit_app()

    def navigate(self, key: str):
        page = self.pages[key]
        self.stack.setCurrentWidget(page)
        self.sidebar.select(key)
        page.refresh()
        eff = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(eff)
        anim = QPropertyAnimation(eff, b"opacity", page)
        anim.setDuration(160)
        anim.setStartValue(0.35)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.finished.connect(lambda: page.setGraphicsEffect(None))
        anim.start()
        self._anim = anim

    def _go_ai_settings(self, _=None):
        self.navigate("settings")
        self.pages["settings"].show_tab("ai")

    def open_email(self, e):
        self.navigate("inbox")
        self.pages["inbox"].select_email(e)

    def open_event(self, e):
        self.navigate("calendar")
        self.pages["calendar"].open_event(e)

    def refresh_all(self):
        current = self.stack.currentWidget()
        if current is not None:
            current.refresh()
        acct = self.core.accounts.get("gmail") or self.core.accounts.get("calendar") or ""
        self.sidebar.set_profile(self.core.repos.settings.get("user_name"), acct)

    def _tick(self):
        if self.stack.currentWidget() in (self.pages["overview"], self.pages["briefing"]):
            self.stack.currentWidget().refresh()

    def _on_state(self, state: str, msg: str):
        self.sidebar.set_state(state, msg)
        if getattr(self, "tray", None):
            self.tray.setToolTip(f"NEXUS — {msg}")
        if self.stack.currentWidget() is self.pages.get("settings") or self.stack.currentWidget() is self.pages.get("overview"):
            self.stack.currentWidget().refresh()

    def _on_busy(self, busy: bool, msg: str):
        self.busy.setVisible(busy)
        self.sidebar.set_busy(busy)
        if msg:
            self.busy.setToolTip(msg)

    def show_toast(self, text: str, kind: str = "info"):
        if kind == "info" and not self.core.repos.settings.get_bool("notifications"):
            return
        t = Toast(self.centralWidget(), text, kind)
        t.destroyed.connect(lambda *_: self._layout_toasts())
        self._toasts = [x for x in self._toasts if _alive(x)] + [t]
        t.show()
        self._layout_toasts()

    def _layout_toasts(self):
        if not _alive(self):
            return
        self._toasts = [x for x in self._toasts if _alive(x)]
        y = self.centralWidget().height() - 24
        for t in reversed(self._toasts):
            t.adjustSize()
            y -= t.height()
            t.move(self.centralWidget().width() - t.width() - 24, y)
            y -= 10

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._layout_toasts()


def _alive(w) -> bool:
    try:
        w.isVisible()
        return True
    except RuntimeError:
        return False
