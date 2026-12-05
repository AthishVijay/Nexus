"""Headless UI smoke tests (offscreen Qt). Uses a throwaway data directory."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

try:  # must precede any nexus import
    from . import _testenv  # noqa: F401
except ImportError:
    import _testenv  # noqa: F401

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from nexus.app import create_app  # noqa: E402
from nexus.config import DB_PATH, ensure_dirs  # noqa: E402

# Refuse to run against the real database.
assert str(DB_PATH).startswith(os.environ["NEXUS_TEST_TMP"]), f"UI tests would use {DB_PATH}"
from nexus.integrations.base import ConnectionState  # noqa: E402


class UISmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ensure_dirs()
        cls.app, cls.core, cls.win = create_app([sys.argv[0]])
        cls.win.show()

    def test_all_pages_render(self):
        for key in ["overview", "inbox", "calendar", "tasks", "briefing", "assistant", "settings"]:
            self.win.navigate(key)
            self.app.processEvents()
            self.assertIs(self.win.stack.currentWidget(), self.win.pages[key])

    def test_disconnected_state(self):
        self.assertIn(self.core.state, (ConnectionState.DISCONNECTED, ConnectionState.AUTH_REQUIRED,
                                        ConnectionState.CONNECTING))
        self.win.navigate("overview")
        dash = self.win.pages["overview"]
        if not self.core.has_credentials():
            self.assertFalse(dash.onboarding.isHidden())

    def test_missing_ai_shows_setup(self):
        self.core.repos.settings.set("ai_provider", "none")
        self.core.reload_ai()
        self.win.navigate("assistant")
        self.assertEqual(self.win.pages["assistant"].stack.currentIndex(), 0)

    def test_task_flow_and_delete_confirmation(self):
        t = self.core.tasks.create("UI test task", priority="high", due=datetime.now() + timedelta(hours=2))
        self.core.tasks_changed.emit()
        page = self.win.pages["tasks"]
        self.win.navigate("tasks")
        self.assertTrue(any(x.title == "UI test task" for x in self.core.tasks.list("pending")))
        import nexus.ui.tasks as tasks_mod
        orig = tasks_mod.confirm
        try:
            tasks_mod.confirm = lambda *a, **k: False      # user presses Cancel
            page.delete_task(t)
            self.assertIsNotNone(self.core.repos.tasks.get(t.id))
            tasks_mod.confirm = lambda *a, **k: True       # user confirms
            page.delete_task(t)
            self.assertIsNone(self.core.repos.tasks.get(t.id))
        finally:
            tasks_mod.confirm = orig

    def test_task_dialog_opens_and_returns_values(self):
        from nexus.ui.tasks import TaskDialog
        due = datetime(2026, 12, 9, 17, 30)
        d = TaskDialog(self.win, title="Submit lab", due=due)
        v = d.values()
        self.assertEqual((v["title"], v["due"]), ("Submit lab", due))
        d2 = TaskDialog(self.win)  # default due date path
        self.assertIsNone(d2.values()["due"])

    def test_event_dialog_opens_and_validates(self):
        from nexus.ui.event_dialog import EventDialog
        d = EventDialog(self.win, "me@example.com", "UTC", title="RoboFiesta", start=datetime(2026, 12, 9, 9),
                        end=datetime(2026, 12, 10, 9), all_day=True)
        v = d.values()
        self.assertEqual((v["start"], v["end"], v["all_day"]), (datetime(2026, 12, 9), datetime(2026, 12, 10), True))
        d.title.setText("")
        d._confirm()
        self.assertIn("title", d.error.text())
        timed = EventDialog(self.win, "", "UTC", title="Exam", start=datetime(2026, 12, 9, 10))
        self.assertEqual(timed.values()["end"], datetime(2026, 12, 9, 11))

    def test_calendar_navigation(self):
        page = self.win.pages["calendar"]
        self.win.navigate("calendar")
        for v in ("month", "week", "day", "upcoming"):
            page.set_view(v)
            page._step(1)
            page._step(-1)
            self.app.processEvents()
        page._today()
        self.assertEqual(page.anchor, datetime.now().date())


if __name__ == "__main__":
    unittest.main()


class UISmokeSignIn(unittest.TestCase):
    def test_sign_in_button_passes_a_callable(self):
        app = QApplication.instance()
        core = UISmoke.core if hasattr(UISmoke, "core") else None
        if core is None:
            self.skipTest("app not created")
        captured = {}
        import nexus.services.sync_service as ss
        orig_run = core.run
        core.run = lambda fn, *a, **k: captured.setdefault("fn", fn)
        orig_open = ss.webbrowser.open
        ss.webbrowser.open = lambda url: captured.setdefault("url", url)
        try:
            core.sign_in(False)   # what a QPushButton's clicked(bool) delivers
            self.assertIn("fn", captured)
            import nexus.integrations.oauth as oa
            core.oauth.sign_in = lambda open_url, cancel=None: open_url("https://example.test/auth")
            captured["fn"]()
            self.assertEqual(captured["url"], "https://example.test/auth")
        finally:
            core.run = orig_run
            ss.webbrowser.open = orig_open


class UIFixes(unittest.TestCase):
    def setUp(self):
        if not hasattr(UISmoke, "core"):  # classes run alphabetically; create the app if needed
            UISmoke.setUpClass()
        self.core = UISmoke.core

    def test_labels_never_render_html(self):
        from PySide6.QtCore import Qt
        from nexus.ui.widgets.common import label
        self.assertEqual(label("<b>URGENT</b>").textFormat(), Qt.PlainText)

    def test_only_one_sync_at_a_time(self):
        calls = []
        core = self.core
        orig_run, orig_state = core.run, core.state
        core.run = lambda fn, *a, **k: calls.append(fn)
        core.state = ConnectionState.CONNECTED
        try:
            core.sync()
            core.sync()
            self.assertEqual(len(calls), 1)
        finally:
            core._syncing = False
            core.run, core.state = orig_run, orig_state

    def test_ai_summary_throttled_until_data_changes(self):
        core = self.core
        core.ai_summary, core._ai_at = "", None
        self.assertTrue(core._ai_summary_due())
        core.ai_summary, core._ai_sig, core._ai_at = "x", core._data_signature(), datetime.now()
        self.assertFalse(core._ai_summary_due())          # nothing changed
        core._ai_sig = "different"
        self.assertFalse(core._ai_summary_due())          # changed, but too soon
        core._ai_at = datetime.now() - timedelta(minutes=31)
        self.assertTrue(core._ai_summary_due())           # changed and 30+ minutes old
        core.ai_summary, core._ai_sig, core._ai_at = "", None, None

    def test_close_hides_to_tray_when_enabled(self):
        from PySide6.QtGui import QCloseEvent
        win = UISmoke.win
        s = self.core.repos.settings

        class FakeTray:
            def hide(self):
                pass

            def setToolTip(self, _):
                pass

        orig = win.tray
        win.tray = FakeTray()
        try:
            s.set("close_to_tray", "1")
            win.show()
            ev = QCloseEvent()
            win.closeEvent(ev)
            self.assertFalse(ev.isAccepted())
            self.assertFalse(win.isVisible())
            self.assertEqual(s.get("tray_hint_shown"), "1")
            win.show_window()
            self.assertTrue(win.isVisible())
        finally:
            win.tray = orig

    def test_second_launch_hands_off_to_running_instance(self):
        from PySide6.QtNetwork import QLocalServer
        from nexus.app import _hand_off_to_running_instance
        path = os.path.join(os.environ["NEXUS_TEST_TMP"], "nexus-test.sock")
        self.assertFalse(_hand_off_to_running_instance(path))  # nothing running yet
        server = QLocalServer()
        self.assertTrue(server.listen(path))
        got = []
        server.newConnection.connect(lambda: got.append(server.nextPendingConnection()))
        try:
            self.assertTrue(_hand_off_to_running_instance(path))
            for _ in range(20):
                QApplication.processEvents()
            self.assertTrue(got)
        finally:
            server.close()
