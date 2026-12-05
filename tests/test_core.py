"""Core tests. Run: .venv/bin/python -m unittest discover -s tests -v"""
from __future__ import annotations

try:  # must precede any nexus import
    from . import _testenv  # noqa: F401
except ImportError:
    import _testenv  # noqa: F401

import json
import os
import sqlite3
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

from nexus.ai.provider import AINotConfigured, NoProvider
from nexus.ai.summarizer import build_context, offline_insight
from nexus.database.db import Database
from nexus.database.models import Email, Event, Task
from nexus.database.repositories import Repositories
from nexus.integrations.base import AuthRequired, IntegrationError, ReadOnlyViolation, ToolCallError
from nexus.integrations.gmail import categorize, extract_dates, parse_item, suggest_actions
from nexus.integrations.google_calendar import parse_event
from nexus.integrations.zapier_mcp import ZapierMCPClient
from nexus.services.briefing_service import build_briefing, events_on, unified_timeline


class DBTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "nexus.db"
        self.db = Database(self.path)
        self.r = Repositories(self.db)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_schema_created_and_versioned(self):
        self.assertEqual(self.db.version, 1)
        tables = {r[0] for r in self.db.query("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"settings", "tasks", "email_cache", "event_cache", "sync_state"} <= tables)

    def test_task_crud_and_persistence(self):
        t = self.r.tasks.add(Task(None, "Write report", "notes", "high", datetime.now() + timedelta(days=1)))
        self.assertIsNotNone(t.id)
        t.title, t.priority = "Write final report", "urgent"
        self.r.tasks.update(t)
        self.r.tasks.set_completed(t.id, True)
        self.db.close()
        db2 = Database(self.path)  # reopen: data must survive, no migration re-run
        r2 = Repositories(db2)
        got = r2.tasks.get(t.id)
        self.assertEqual(got.title, "Write final report")
        self.assertEqual(got.priority, "urgent")
        self.assertTrue(got.completed)
        r2.tasks.delete(t.id)
        self.assertIsNone(r2.tasks.get(t.id))
        self.db = db2

    def test_task_validation(self):
        with self.assertRaises(ValueError):
            self.r.tasks.add(Task(None, "  "))
        with self.assertRaises(ValueError):
            self.r.tasks.add(Task(None, "x", priority="critical"))

    def test_task_views(self):
        now = datetime.now()
        self.r.tasks.add(Task(None, "overdue", due=now - timedelta(days=2)))
        self.r.tasks.add(Task(None, "today", due=now.replace(hour=23, minute=0)))
        self.r.tasks.add(Task(None, "later", due=now + timedelta(days=5)))
        done = self.r.tasks.add(Task(None, "done"))
        self.r.tasks.set_completed(done.id, True)
        names = lambda v: {t.title for t in self.r.tasks.search(view=v)}
        self.assertEqual(names("overdue"), {"overdue"})
        self.assertIn("today", names("today"))
        self.assertEqual(names("upcoming"), {"later"})
        self.assertEqual(names("completed"), {"done"})
        self.assertEqual({t.title for t in self.r.tasks.search(text="LAT")}, {"later"})

    def test_sql_injection_is_inert(self):
        evil = "x'); DROP TABLE tasks; --"
        self.r.tasks.add(Task(None, evil))
        self.r.settings.set(evil, evil)
        self.assertEqual(self.r.tasks.all()[0].title, evil)
        self.assertEqual(self.r.settings.get(evil), evil)

    def test_settings_defaults(self):
        self.assertEqual(self.r.settings.get("briefing_time"), "08:00")
        self.r.settings.set("briefing_time", "07:30")
        self.assertEqual(self.r.settings.get("briefing_time"), "07:30")

    def test_email_cache_never_stores_body(self):
        e = Email("1", "t", "A", "a@x.com", "Hi", "snip", datetime.now(), True, False, body="SECRET BODY TEXT")
        self.r.emails.replace([e])
        raw = self.path.read_bytes() + (self.path.with_suffix(".db-wal").read_bytes()
                                        if self.path.with_suffix(".db-wal").exists() else b"")
        self.assertNotIn(b"SECRET BODY TEXT", raw)
        self.assertEqual(self.r.emails.all()[0].subject, "Hi")

    def test_existing_db_is_backed_up_not_overwritten_on_migration(self):
        self.db.close()
        legacy = Path(self.tmp.name) / "legacy.db"
        con = sqlite3.connect(legacy)
        con.execute("CREATE TABLE keepme(x)")
        con.execute("INSERT INTO keepme VALUES (42)")
        con.commit()
        con.close()
        db = Database(legacy)
        self.assertEqual(db.query("SELECT x FROM keepme")[0][0], 42)
        self.assertTrue(list(Path(self.tmp.name).glob("legacy.backup-v0-*.db")))
        db.close()
        self.db = Database(self.path)


class GmailParsingTests(unittest.TestCase):
    SAMPLE = {  # shape copied from a live Zapier "Find Email" result, contents replaced
        "id": "abc", "message_id": "abc", "thread_id": "th1",
        "message_url": "https://mail.google.com/mail/u/0/#inbox/abc",
        "from": {"name": "Robofiesta Club", "email": "robofiesta@college.edu.in"},
        "subject": "Come back to RoboFiesta for Treasure Hunt!",
        "date": "Wed, 2 Dec 2026 16:47:20 -0600",
        "labels": ["IMPORTANT", "CATEGORY_PERSONAL", "INBOX"],
        "body_plain": "RoboFiesta 2026 | 9 and 10 December 2026 RV Institute. Register by 8 December 2026.",
        "raw": {"snippet": "It was great having you &amp; friends"},
    }

    def test_parse(self):
        e = parse_item(self.SAMPLE)
        self.assertEqual(e.sender_email, "robofiesta@college.edu.in")
        self.assertEqual(e.snippet, "It was great having you & friends")
        self.assertTrue(e.important)
        self.assertFalse(e.unread)
        self.assertEqual(e.category, "College")
        self.assertIsNotNone(e.received)
        self.assertIsNone(e.received.tzinfo)

    def test_string_from_and_missing_fields(self):
        e = parse_item({"id": "z", "from": "Amy Lee <amy@example.com>", "subject": "", "labels": "UNREAD,INBOX"})
        self.assertEqual((e.sender_name, e.sender_email), ("Amy Lee", "amy@example.com"))
        self.assertTrue(e.unread)
        self.assertIsNone(parse_item({"subject": "no id"}))
        self.assertIsNone(parse_item("garbage"))

    def test_categories(self):
        mk = lambda **k: Email(**{"id": "1", "thread_id": "", "sender_name": "", "sender_email": "", "subject": "",
                                  "snippet": "", "received": None, "unread": False, "important": False, **k})
        self.assertEqual(categorize(mk(sender_email="alerts@hdfcbank.bank.in", subject="You have done a UPI txn")), "Finance")
        self.assertEqual(categorize(mk(sender_email="noreply@github.com", subject="[GitHub] Please verify your device")), "Notifications")
        self.assertEqual(categorize(mk(sender_email="no-reply@kaggle.com", subject="Competition Launch")), "Projects")
        self.assertEqual(categorize(mk(sender_email="friend@gmail.com", subject="dinner?", labels=["CATEGORY_PERSONAL"])), "Personal")

    def test_dates_and_suggestions(self):
        found = [t[0] for t in extract_dates("Entry Deadline: February 22, 2027 and also 9 and 10 December 2026, 01.12.2026")]
        self.assertIn(datetime(2027, 2, 22), found)
        self.assertIn(datetime(2026, 12, 9), found)
        self.assertIn(datetime(2026, 12, 1), found)
        future = parse_item({**self.SAMPLE, "body_plain": "Submit the form by 8 December 2099."})
        sug = suggest_actions(future)
        self.assertTrue(sug and sug[0]["due"].date() == datetime(2099, 12, 8).date())
        self.assertIn("Deadline", sug[0]["reason"])
        event = parse_item({**self.SAMPLE, "body_plain": "RoboFiesta | 9 and 10 December 2099, college campus"})
        s2 = suggest_actions(event)
        self.assertEqual((s2[0]["due"].day, s2[0]["end"].day, s2[0]["all_day"]), (9, 10, True))
        notif = parse_item({**self.SAMPLE, "from": {"email": "no-reply@accounts.google.com"},
                            "subject": "Security alert", "body_plain": "on 9 December 2099"})
        self.assertEqual(suggest_actions(notif), [])


class CalendarParsingTests(unittest.TestCase):
    def test_timed_event_converted_to_calendar_timezone(self):
        tz = ZoneInfo("Asia/Kolkata")
        e = parse_event({"id": "e1", "summary": "Standup", "start": {"dateTime": "2026-12-04T09:00:00Z"},
                         "end": {"dateTime": "2026-12-04T09:30:00Z"}, "hangoutLink": "https://meet.google.com/x"}, tz)
        self.assertEqual(e.start, datetime(2026, 12, 4, 14, 30))
        self.assertEqual(e.meeting_link, "https://meet.google.com/x")
        self.assertFalse(e.all_day)

    def test_all_day_and_flattened_keys_and_cancelled(self):
        tz = ZoneInfo("UTC")
        e = parse_event({"id": "e2", "summary": "Fest", "start__date": "2026-12-09", "end__date": "2026-12-11"}, tz)
        self.assertTrue(e.all_day)
        self.assertEqual(len(events_on([e], datetime(2026, 12, 10).date())), 1)
        self.assertEqual(len(events_on([e], datetime(2026, 12, 11).date())), 0)
        self.assertIsNone(parse_event({"id": "e3", "status": "cancelled", "start": {"date": "2026-12-01"}}, tz))


class EventCreationTests(unittest.TestCase):
    def test_params_timed_and_all_day(self):
        from nexus.integrations.google_calendar import event_params
        tz = ZoneInfo("Asia/Kolkata")
        p = event_params("Exam", datetime(2026, 12, 9, 10), datetime(2026, 12, 9, 12), False, tz, "Hall A", "notes")
        self.assertEqual(p["start__dateTime"], "2026-12-09T10:00:00+05:30")
        self.assertEqual(p["all_day"], "no")
        self.assertEqual(p["calendarid"], "primary")
        a = event_params("RoboFiesta", datetime(2026, 12, 9), datetime(2026, 12, 10), True, tz)
        self.assertEqual((a["start__dateTime"], a["end__dateTime"], a["all_day"]), ("2026-12-09", "2026-12-11", "yes"))
        with self.assertRaises(ValueError):
            event_params("x", datetime(2026, 12, 9, 12), datetime(2026, 12, 9, 11), False, tz)
        with self.assertRaises(ValueError):
            event_params("  ", datetime(2026, 12, 9), datetime(2026, 12, 9), True, tz)

    def test_check_created_flags_mismatch(self):
        from nexus.integrations.google_calendar import check_created
        ok = Event("1", "Fest", datetime(2026, 12, 9), datetime(2026, 12, 11), all_day=True)
        self.assertEqual(check_created(ok, datetime(2026, 12, 9), datetime(2026, 12, 10), True), "")
        off = Event("1", "Fest", datetime(2026, 12, 9), datetime(2026, 12, 12), all_day=True)
        self.assertIn("Google stored it", check_created(off, datetime(2026, 12, 9), datetime(2026, 12, 10), True))
        self.assertIn("didn't return", check_created(None, datetime(2026, 12, 9), datetime(2026, 12, 10), True))


class BriefingTests(unittest.TestCase):
    def test_timeline_only_contains_real_items(self):
        now = datetime.now()
        self.assertEqual(unified_timeline(now.date(), [], [], []), [])
        ev = Event("1", "Lecture", now.replace(hour=9, minute=0), now.replace(hour=10, minute=0))
        t = Task(1, "Lab record", due=now.replace(hour=20, minute=0))
        items = unified_timeline(now.date(), [], [ev], [t])
        self.assertEqual([i.kind for i in items], ["event", "task"])

    def test_briefing_and_insight(self):
        b = build_briefing([], [], [])
        self.assertEqual(b.schedule, [])
        self.assertIn("No calendar events today.", b.insight)
        self.assertIn("(none retrieved)", build_context([], [], []))


class AITests(unittest.TestCase):
    def test_no_provider_is_safe(self):
        p = NoProvider()
        self.assertFalse(p.configured)
        with self.assertRaises(AINotConfigured):
            p.complete("s", [])


# ---------- MCP client against a local fake server ----------------------------------------------
class FakeOAuth:
    def __init__(self, token="good"):
        self.token = token
        self.refreshed = 0

    def access_token(self):
        return self.token

    def force_refresh(self):
        self.refreshed += 1
        raise AuthRequired("expired")


class FakeMCP(BaseHTTPRequestHandler):
    calls: list = []
    mode = "ok"

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeMCP.calls.append((body.get("method"), dict(self.headers)))
        if self.headers.get("Authorization") != "Bearer good":
            self.send_response(401)
            self.end_headers()
            return
        if FakeMCP.mode == "500":
            self.send_response(500)
            self.end_headers()
            return
        if "id" not in body:
            self.send_response(202)
            self.end_headers()
            return
        m = body["method"]
        if m == "initialize":
            result = {"protocolVersion": "2025-06-18", "serverInfo": {"name": "fake-zapier"}, "capabilities": {}}
        elif m == "tools/list":
            result = {"tools": [{"name": n} for n in ("inspect_zapier_actions", "execute_zapier_read_action",
                                                      "execute_zapier_write_action")]}
        elif m == "tools/call":
            if body["params"]["arguments"].get("action") == "boom":
                result = {"isError": True, "content": [{"type": "text", "text": "Action failed"}]}
            else:
                result = {"content": [{"type": "text", "text": json.dumps({"results": [{"id": "1"}]})},
                                      {"type": "text", "text": "Action run ID: x"}]}
        msg = {"jsonrpc": "2.0", "id": body["id"], "result": result}
        if m == "tools/call":  # exercise the SSE path
            data = f"event: message\ndata: {json.dumps(msg)}\n\n".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
        else:
            data = json.dumps(msg).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Mcp-Session-Id", "sess-1")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class MCPClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), FakeMCP)
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}/mcp"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        FakeMCP.calls, FakeMCP.mode = [], "ok"

    def test_connect_discover_and_read(self):
        c = ZapierMCPClient(FakeOAuth(), url=self.url, timeout=5)
        info = c.connect()
        self.assertEqual(info["server"]["name"], "fake-zapier")
        out = c.read_action("GoogleMailV2CLIAPI", "message", {"query": "in:inbox"})
        self.assertEqual(out["results"][0]["id"], "1")
        last_headers = FakeMCP.calls[-1][1]
        self.assertEqual(last_headers.get("Mcp-Session-Id"), "sess-1")
        self.assertEqual(last_headers.get("MCP-Protocol-Version"), "2025-06-18")

    def test_read_only_guard(self):
        c = ZapierMCPClient(FakeOAuth(), url=self.url, timeout=5)
        with self.assertRaises(ReadOnlyViolation):
            c.call_tool("execute_zapier_write_action", {"selected_api": "GoogleMailV2CLIAPI", "action": "message"})
        with self.assertRaises(ReadOnlyViolation):
            c.read_action("GoogleMailV2CLIAPI", "delete_email", {})
        self.assertEqual(FakeMCP.calls, [])  # nothing reached the network

    def test_calendar_write_needs_confirmation_and_allowlist(self):
        c = ZapierMCPClient(FakeOAuth(), url=self.url, timeout=5)
        with self.assertRaises(ReadOnlyViolation):
            c.write_action("GoogleCalendarCLIAPI", "detailed_event", {}, user_confirmed=False)
        with self.assertRaises(ReadOnlyViolation):
            c.call_tool("execute_zapier_write_action", {"selected_api": "GoogleCalendarCLIAPI", "action": "detailed_event"})
        with self.assertRaises(ReadOnlyViolation):  # other writes stay blocked even if "confirmed"
            c.write_action("GoogleCalendarCLIAPI", "delete_event", {}, user_confirmed=True)
        with self.assertRaises(ReadOnlyViolation):
            c.write_action("GoogleMailV2CLIAPI", "message", {}, user_confirmed=True)
        self.assertEqual(FakeMCP.calls, [])
        out = c.write_action("GoogleCalendarCLIAPI", "detailed_event", {"summary": "x"}, user_confirmed=True)
        self.assertIn("results", out)
        self.assertEqual(FakeMCP.calls[-1][0], "tools/call")

    def test_auth_required_on_401(self):
        oauth = FakeOAuth(token="bad")
        c = ZapierMCPClient(oauth, url=self.url, timeout=5, max_retries=0)
        with self.assertRaises(AuthRequired):
            c.connect()
        self.assertEqual(oauth.refreshed, 1)
        self.assertEqual(c.state.value, "Authentication required")

    def test_server_error_after_retries(self):
        FakeMCP.mode = "500"
        c = ZapierMCPClient(FakeOAuth(), url=self.url, timeout=5, max_retries=0)
        with self.assertRaises(IntegrationError):
            c.connect()
        self.assertEqual(c.state.value, "Error")

    def test_tool_error_surfaces(self):
        import nexus.integrations.zapier_mcp as zm
        zm.READ_ACTIONS.add(("X", "boom"))
        try:
            c = ZapierMCPClient(FakeOAuth(), url=self.url, timeout=5)
            with self.assertRaises(ToolCallError):
                c.read_action("X", "boom", {})
        finally:
            zm.READ_ACTIONS.discard(("X", "boom"))

    def test_unreachable(self):
        c = ZapierMCPClient(FakeOAuth(), url="http://127.0.0.1:9/mcp", timeout=1, max_retries=0)
        with self.assertRaises(IntegrationError):
            c.connect()


class RedactionTests(unittest.TestCase):
    def test_log_filter_redacts(self):
        import logging
        from nexus.config import _RedactFilter
        rec = logging.LogRecord("x", logging.INFO, "", 0, "Bearer abc.def key sk-ant-123 token=zzz", (), None)
        _RedactFilter().filter(rec)
        msg = rec.getMessage()
        for secret in ("abc.def", "sk-ant-123", "zzz"):
            self.assertNotIn(secret, msg)


class AssistantHistoryTests(unittest.TestCase):
    class _Recorder:
        configured = True

        def __init__(self):
            self.calls = []

        def complete(self, system, messages, max_tokens=1200):
            self.calls.append([m.role for m in messages])
            return "ok"

    def test_requests_always_start_with_a_user_turn(self):
        from nexus.ai.assistant_service import AssistantService
        p = self._Recorder()
        a = AssistantService(p, lambda: ([], [], []))
        for i in range(10):
            a.ask(f"question {i}")
        for roles in p.calls:
            self.assertEqual(roles[0], "user")
            self.assertEqual(roles[-1], "user")
            self.assertLessEqual(len(roles), 12)

    def test_reply_after_reset_is_dropped(self):
        from nexus.ai.assistant_service import AssistantService
        a = AssistantService(None, lambda: ([], [], []))

        class Slow:
            configured = True

            def complete(self, system, messages, max_tokens=1200):
                a.reset()  # user pressed "New chat" while waiting
                return "late"

        a.provider = Slow()
        self.assertEqual(a.ask("hi"), "late")
        self.assertEqual(a.history, [])

    def test_failed_request_leaves_history_unchanged(self):
        from nexus.ai.assistant_service import AssistantService
        a = AssistantService(NoProvider(), lambda: ([], [], []))
        with self.assertRaises(AINotConfigured):
            a.ask("hi")
        self.assertEqual(a.history, [])


class AtomicCacheTests(unittest.TestCase):
    def test_failed_replace_keeps_old_cache(self):
        with tempfile.TemporaryDirectory() as d:
            db = Database(Path(d) / "n.db")
            repos = Repositories(db)
            e = Email(id="1", thread_id="", sender_name="A", sender_email="a@x", subject="s", snippet="p",
                      received=datetime.now(), unread=True, important=False)
            repos.emails.replace([e])
            bad = Email(id="2", thread_id="", sender_name="B", sender_email="b@x", subject="s", snippet="p",
                        received=datetime.now(), unread=True, important=False, labels=object())  # not JSON-able
            with self.assertRaises(TypeError):
                repos.emails.replace([bad])
            self.assertEqual([m.id for m in repos.emails.all()], ["1"])
            db.close()


class ReminderTests(unittest.TestCase):
    def _event(self, mins, **kw):
        now = datetime(2026, 12, 6, 10, 0)
        return Event(id=kw.pop("id", "e1"), title=kw.pop("title", "Standup"), start=now + timedelta(minutes=mins),
                     end=now + timedelta(minutes=mins + 30), **kw)

    def test_events_and_tasks_inside_lead_window(self):
        from nexus.services.notifier import due_reminders
        now = datetime(2026, 12, 6, 10, 0)
        events = [self._event(5, location="Room 4"), self._event(30, id="late"), self._event(-5, id="started"),
                  self._event(3, id="allday", all_day=True)]
        tasks = [Task(id=1, title="Submit lab", due=now + timedelta(minutes=8)),
                 Task(id=2, title="Done already", due=now + timedelta(minutes=8), completed=True),
                 Task(id=3, title="No due date")]
        got = due_reminders(events, tasks, now, 10, set())
        titles = [g[1] for g in got]
        self.assertEqual(titles, ["In 5 min: Standup", "Task due in 8 min: Submit lab"])
        self.assertIn("10:05–10:35 · Room 4", got[0][2])

    def test_each_reminder_sent_once(self):
        from nexus.services.notifier import due_reminders
        now = datetime(2026, 12, 6, 10, 0)
        sent = set()
        first = due_reminders([self._event(5)], [], now, 10, sent)
        sent.update(k for k, _, _ in first)
        self.assertEqual(due_reminders([self._event(5)], [], now + timedelta(minutes=1), 10, sent), [])

    def test_rescheduled_event_reminds_again(self):
        from nexus.services.notifier import due_reminders
        now = datetime(2026, 12, 6, 10, 0)
        sent = {k for k, _, _ in due_reminders([self._event(5)], [], now, 10, set())}
        self.assertEqual(len(due_reminders([self._event(7)], [], now, 10, sent)), 1)

    def test_notify_send_never_parses_text_as_options(self):
        from unittest import mock
        from nexus.services import notifier as n
        d = n.DesktopNotifier("/icon.svg")
        d._bin = "/usr/bin/notify-send"
        with mock.patch.dict(os.environ, {"NEXUS_NO_DESKTOP_NOTIFY": "0"}), \
                mock.patch.object(n.subprocess, "Popen") as popen:
            self.assertTrue(d.send("--help me", "-u critical"))
        cmd = popen.call_args[0][0]
        self.assertEqual(cmd[-3:], ["--", "--help me", "-u critical"])

    def test_notifications_suppressed_in_tests(self):
        from nexus.services.notifier import DesktopNotifier
        self.assertFalse(DesktopNotifier().send("x"))


if __name__ == "__main__":
    unittest.main()
