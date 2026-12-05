"""Application core: owns repositories, integrations and background workers.

All network work runs on a QThreadPool so the GUI never blocks. Results are delivered back on the
GUI thread through Qt signals.
"""
from __future__ import annotations

import hashlib
import logging
import threading
import traceback
import webbrowser
from datetime import datetime, timedelta
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal, Slot

from ..ai.assistant_service import AssistantService
from ..ai.provider import build_provider
from ..config import AI_SUMMARY_MIN_INTERVAL_MIN, ASSETS_DIR, EMAIL_CACHE_MAX_DAYS, EMAIL_CACHE_TTL_MIN
from ..database.db import DatabaseClosed
from ..database.models import Email, Event, Task
from ..database.repositories import Repositories
from ..integrations import secrets
from ..integrations.base import AuthRequired, ConnectionState, IntegrationError
from ..integrations.gmail import GmailService
from ..integrations.google_calendar import CalendarService, local_zone
from ..integrations.oauth import ZapierOAuth
from ..integrations.zapier_mcp import ZapierMCPClient
from .briefing_service import Briefing, build_briefing
from .notifier import DesktopNotifier, Reminders
from .task_service import TaskService

log = logging.getLogger(__name__)


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(object)


class Worker(QRunnable):
    def __init__(self, fn: Callable, *args, **kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.signals = _Signals()
        self.setAutoDelete(True)

    @Slot()
    def run(self):
        try:
            result = self.fn(*self.args, **self.kwargs)
        except DatabaseClosed:
            return  # app is quitting; nothing to deliver
        except Exception as e:  # delivered to UI
            if not isinstance(e, (IntegrationError,)):
                log.error("Background task failed: %s\n%s", type(e).__name__, traceback.format_exc(limit=3))
            self.signals.failed.emit(e)
        else:
            self.signals.done.emit(result)


class AppCore(QObject):
    state_changed = Signal(str, str)        # ConnectionState value, message
    data_changed = Signal()
    tasks_changed = Signal()
    busy_changed = Signal(bool, str)
    toast = Signal(str, str)                # message, kind(info|success|warning|error)
    ai_changed = Signal()

    def __init__(self, repos: Repositories):
        super().__init__()
        self.repos = repos
        self.pool = QThreadPool.globalInstance()
        self.pool.setMaxThreadCount(4)
        self.oauth = ZapierOAuth()
        self.client = ZapierMCPClient(self.oauth)
        self.gmail = GmailService(self.client)
        self.calendar = CalendarService(self.client)
        self.tasks = TaskService(repos.tasks)
        self.state = ConnectionState.DISCONNECTED
        self.state_message = "Not connected"
        self.missing_actions: list = []
        self.accounts: dict[str, str] = {}
        self._busy = 0
        self._cancel_signin: Optional[threading.Event] = None
        self._workers: set = set()
        self.emails: list[Email] = repos.emails.all()
        self.events: list[Event] = repos.events.all()
        self.ai_summary = ""
        self._syncing = False       # one sync at a time
        self._connecting = False    # one connection attempt at a time
        self._ai_running = False
        self._ai_sig: Optional[str] = None      # fingerprint of the data the AI summary was written from
        self._ai_at: Optional[datetime] = None
        self.provider = build_provider(repos.settings)
        self.assistant = AssistantService(self.provider, self.snapshot, self._search_email_sync,
                                          tone=repos.settings.get("ai_tone"))
        self.notifier = DesktopNotifier(str(ASSETS_DIR / "icons" / "nexus.svg"))
        self.reminders = Reminders(self, self.notifier, self)

    def notify(self, title: str, body: str = "") -> bool:
        """Desktop notification, if the user has them on."""
        if not self.repos.settings.get_bool("desktop_notifications"):
            return False
        return self.notifier.send(title, body)

    # ---- helpers -----------------------------------------------------------
    def run(self, fn: Callable, on_done: Optional[Callable[[Any], None]] = None,
            on_error: Optional[Callable[[Exception], None]] = None, busy: str = "") -> None:
        w = Worker(fn)
        self._workers.add(w)

        def finish():
            self._workers.discard(w)
            if busy:
                self._set_busy(-1, "")

        def ok(r):
            finish()
            if on_done:
                on_done(r)

        def bad(e):
            finish()
            (on_error or self._default_error)(e)

        w.signals.done.connect(ok)
        w.signals.failed.connect(bad)
        if busy:
            self._set_busy(+1, busy)
        self.pool.start(w)

    def _set_busy(self, delta: int, msg: str):
        self._busy = max(0, self._busy + delta)
        self.busy_changed.emit(self._busy > 0, msg)

    def _default_error(self, e: Exception):
        if isinstance(e, AuthRequired):
            self._set_state(ConnectionState.AUTH_REQUIRED, str(e))
        self.toast.emit(str(e) or type(e).__name__, "error")

    def _set_state(self, state: ConnectionState, msg: str):
        self.state, self.state_message = state, msg
        self.state_changed.emit(state.value, msg)

    def snapshot(self) -> tuple[list[Email], list[Event], list[Task]]:
        return list(self.emails), list(self.events), self.repos.tasks.all()

    def tz(self):
        return local_zone(self.repos.settings.get("timezone") or self.repos.settings.get("calendar_timezone", ""))

    def timezone_label(self) -> str:
        explicit = self.repos.settings.get("timezone")
        cal = self.repos.settings.get("calendar_timezone", "")
        if explicit:
            return f"{explicit} (set manually)"
        if cal:
            return f"{cal} (from Google Calendar)"
        return f"{datetime.now().astimezone().tzname()} (system)"

    def has_credentials(self) -> bool:
        return self.oauth.has_tokens() or bool(self.oauth.manual_token())

    def briefing(self) -> Briefing:
        b = build_briefing(*self.snapshot())
        b.ai_summary = self.ai_summary
        return b

    def last_sync(self) -> Optional[datetime]:
        vals = [self.repos.sync.get(s)["last_success"] for s in ("gmail", "calendar")]
        vals = [v for v in vals if v]
        return max(vals) if vals else None

    # ---- connection --------------------------------------------------------
    def startup(self):
        if not self.has_credentials():
            self._set_state(ConnectionState.DISCONNECTED, "Zapier not connected")
            return
        self.connect_and_sync(refresh=self.repos.settings.get_bool("launch_refresh"))

    def connect_and_sync(self, refresh: bool = True):
        if self._connecting:
            return
        self._connecting = True
        self._set_state(ConnectionState.CONNECTING, "Connecting to Zapier MCP…")

        def work():
            self.client.reset()
            info = self.client.connect()
            missing = self.client.missing_actions()
            accounts = {}
            for api, label in (("GoogleMailV2CLIAPI", "gmail"), ("GoogleCalendarCLIAPI", "calendar")):
                if not any(m[0] == api for m in missing):
                    try:
                        accounts[label] = self.client.connected_account(api)
                    except IntegrationError:
                        pass
            return info, missing, accounts

        def done(r):
            self._connecting = False
            info, missing, accounts = r
            self.missing_actions, self.accounts = missing, accounts
            if missing:
                labels = ", ".join(sorted({m[2] for m in missing}))
                self._set_state(ConnectionState.AUTH_REQUIRED, f"Zapier connected — enable read access for {labels}")
            else:
                self._set_state(ConnectionState.CONNECTED, "Connected to Zapier MCP")
                self._check_expected_account()
                if refresh or self._cache_stale():
                    self.sync()
            self.data_changed.emit()

        def fail(e):
            self._connecting = False
            st = ConnectionState.AUTH_REQUIRED if isinstance(e, AuthRequired) else ConnectionState.ERROR
            self._set_state(st, str(e))
            self.data_changed.emit()

        self.run(work, done, fail, busy="Connecting…")

    def _check_expected_account(self):
        expected = self.repos.settings.get("expected_google_account").strip().lower()
        for label, acct in self.accounts.items():
            if expected and acct and expected not in acct.lower():
                self.toast.emit(f"{label.title()} is connected as {acct}, not {expected}. "
                                "Switch accounts in Zapier if that's not intended.", "warning")

    def _cache_stale(self) -> bool:
        last = self.last_sync()
        return not last or datetime.now() - last > timedelta(minutes=EMAIL_CACHE_TTL_MIN)

    def sign_in(self, on_url: Optional[Callable[[str], None]] = None):
        if not callable(on_url):  # Qt signals may pass a 'checked' bool
            on_url = webbrowser.open
        if self._cancel_signin:
            self._cancel_signin.set()  # stop a sign-in that's still waiting
        self._cancel_signin = threading.Event()
        self._set_state(ConnectionState.CONNECTING, "Waiting for Zapier sign-in in your browser…")

        def work():
            self.oauth.sign_in(open_url=on_url, cancel=self._cancel_signin)

        def done(_):
            self.toast.emit("Signed in to Zapier.", "success")
            self.connect_and_sync()

        def fail(e):
            self._set_state(ConnectionState.AUTH_REQUIRED if isinstance(e, AuthRequired) else ConnectionState.DISCONNECTED, str(e))
            self.toast.emit(str(e), "error")

        self.run(work, done, fail, busy="Waiting for sign-in…")

    def cancel_sign_in(self):
        if self._cancel_signin:
            self._cancel_signin.set()

    def use_manual_token(self, token: str):
        try:
            self.oauth.set_manual_token(token)
        except RuntimeError as e:
            self.toast.emit(str(e), "error")
            return
        self.connect_and_sync()

    def disconnect(self):
        def work():
            self.oauth.sign_out()
        def done(_):
            self.client.reset()
            self.accounts, self.missing_actions = {}, []
            self._set_state(ConnectionState.DISCONNECTED, "Zapier disconnected")
            self.toast.emit("Disconnected from Zapier. Cached data was kept; clear it in Settings → Privacy.", "info")
            self.data_changed.emit()
        self.run(work, done, busy="Disconnecting…")

    def enable_required_actions(self):
        def work():
            return self.client.enable_required()
        def done(urls):
            if urls:
                for u in urls:
                    webbrowser.open(u)
                self.toast.emit("Zapier opened a sign-in page for your Google account. Finish it, then press Reconnect.", "info")
            else:
                self.toast.emit("Gmail and Calendar read access enabled.", "success")
            self.connect_and_sync()
        self.run(work, done, busy="Enabling read access…")

    # ---- approved calendar writes ---------------------------------------------
    def create_event(self, title: str, start: datetime, end: datetime, all_day: bool, location: str = "",
                     description: str = "", on_done: Optional[Callable[[Any], None]] = None):
        """Create one Google Calendar event. Called only after the user confirms the event dialog."""
        from ..config import CALENDAR_API, CALENDAR_CREATE_EVENT
        from ..integrations.google_calendar import check_created, event_params
        if self.state != ConnectionState.CONNECTED:
            self.toast.emit("Connect Google Calendar first (Settings → Integrations).", "warning")
            return
        tz = self.tz()
        params = event_params(title, start, end, all_day, tz, location, description)

        def work():
            urls = self.client.ensure_action(CALENDAR_API, CALENDAR_CREATE_EVENT, "Google Calendar")
            if urls:
                return {"auth_urls": urls}
            created = self.calendar.create_event(params, tz, user_confirmed=True)
            return {"created": created, "warning": check_created(created, start, end, all_day)}

        def done(r):
            if r.get("auth_urls"):
                for u in r["auth_urls"]:
                    webbrowser.open(u)
                self.toast.emit("Zapier needs you to approve calendar access in your browser. "
                                "Then press Add to calendar again.", "warning")
                return
            if r["warning"]:
                self.toast.emit(r["warning"], "warning")
            else:
                self.toast.emit(f"Added “{title}” to Google Calendar.", "success")
            if on_done:
                on_done(r["created"])
            self.sync()

        self.run(work, done, busy="Adding to Google Calendar…")

    # ---- sync --------------------------------------------------------------
    def sync(self, force_ai: bool = False):
        """Fetch Gmail and Calendar. force_ai rewrites the AI summary even if the data didn't change."""
        if self._syncing:
            return
        if self.state != ConnectionState.CONNECTED:
            if self.has_credentials():
                self.connect_and_sync()
            else:
                self.toast.emit("Connect Zapier in Settings → Integrations first.", "warning")
            return
        settings = self.repos.settings
        self._syncing = True

        def work():
            results, errors = {}, {}
            try:
                if not settings.get("timezone") and not settings.get("calendar_timezone", ""):
                    tzname = self.calendar.timezone_name()
                    if tzname:
                        results["tzname"] = tzname
            except IntegrationError as e:
                log.info("Calendar timezone lookup failed: %s", e)
            try:
                results["emails"] = self.gmail.fetch(settings.get("gmail_query"))
            except IntegrationError as e:
                errors["gmail"] = e
            try:
                tz = local_zone(settings.get("timezone") or results.get("tzname") or settings.get("calendar_timezone", ""))
                now = datetime.now()
                start = (now - timedelta(days=31)).replace(hour=0, minute=0, second=0, microsecond=0)
                results["events"] = self.calendar.fetch(start, now + timedelta(days=120), tz)
            except IntegrationError as e:
                errors["calendar"] = e
            return results, errors

        def done(r):
            self._syncing = False
            results, errors = r
            if "tzname" in results:
                settings.set("calendar_timezone", results["tzname"])
            if "emails" in results:
                self.emails = results["emails"]
                self.repos.emails.replace(self.emails)
                self.repos.emails.purge_older_than(EMAIL_CACHE_MAX_DAYS)
                self.repos.sync.mark("gmail", True)
            if "events" in results:
                self.events = results["events"]
                self.repos.events.replace(self.events)
                self.repos.sync.mark("calendar", True)
            for src, e in errors.items():
                self.repos.sync.mark(src, False, str(e))
                if isinstance(e, AuthRequired):
                    self._set_state(ConnectionState.AUTH_REQUIRED, str(e))
            if errors:
                self.toast.emit("Sync problem: " + "; ".join(f"{k}: {v}" for k, v in errors.items()), "error")
            else:
                self.toast.emit(f"Synced {len(self.emails)} emails and {len(self.events)} events.", "success")
            self.data_changed.emit()
            if self.provider.configured and not errors and (force_ai or self._ai_summary_due()):
                self.refresh_ai_summary()

        def fail(e):
            self._syncing = False
            self._default_error(e)

        self.run(work, done, fail, busy="Syncing Gmail and Calendar…")

    def _search_email_sync(self, text: str) -> list[Email]:
        if self.state != ConnectionState.CONNECTED:
            raise IntegrationError("Gmail isn't connected, so I can't search it right now.")
        return self.gmail.search(text)

    def search_email(self, text: str, on_done: Callable[[list], None]):
        self.run(lambda: self._search_email_sync(text), on_done, busy="Searching Gmail…")

    # ---- AI ----------------------------------------------------------------
    def reload_ai(self):
        self.provider = build_provider(self.repos.settings)
        self.assistant.provider = self.provider
        self.assistant.tone = self.repos.settings.get("ai_tone")
        self.ai_changed.emit()

    def _data_signature(self) -> str:
        """Fingerprint of what the AI summary depends on: emails, events, open tasks and the date."""
        emails, events, tasks = self.snapshot()
        parts = [datetime.now().date().isoformat()]
        parts += [f"{e.id}:{int(e.unread)}" for e in emails]
        parts += [f"{e.id}:{e.start}:{e.end}" for e in events]
        parts += [f"{t.id}:{int(t.completed)}:{t.due}:{t.priority}" for t in tasks]
        return hashlib.sha256("|".join(parts).encode()).hexdigest()

    def _ai_summary_due(self) -> bool:
        """Automatic refreshes only: write a new summary when the data changed, at most every 30 minutes."""
        if not self.ai_summary or self._ai_at is None:
            return True
        if self._ai_at.date() != datetime.now().date():
            return True
        return (self._data_signature() != self._ai_sig
                and datetime.now() - self._ai_at >= timedelta(minutes=AI_SUMMARY_MIN_INTERVAL_MIN))

    def refresh_ai_summary(self, on_done: Optional[Callable[[str], None]] = None):
        if not self.provider.configured or self._ai_running:
            return
        self._ai_running = True
        sig = self._data_signature()

        def done(text):
            self._ai_running = False
            self.ai_summary, self._ai_sig, self._ai_at = text, sig, datetime.now()
            self.data_changed.emit()
            if on_done:
                on_done(text)

        def fail(e):
            self._ai_running = False
            self._default_error(e)

        self.run(self.assistant.daily_summary, done, fail, busy="Writing your AI summary…")

    # ---- privacy -----------------------------------------------------------
    def clear_cache(self):
        self.repos.emails.clear()
        self.repos.events.clear()
        self.repos.sync.clear()
        self.emails, self.events, self.ai_summary = [], [], ""
        self._ai_sig = self._ai_at = None
        self.data_changed.emit()
        self.toast.emit("Cached email and calendar data cleared.", "success")

    def remove_ai_key(self):
        secrets.delete(secrets.ANTHROPIC_KEY)
        self.repos.settings.set("ai_provider", "none")
        self.reload_ai()

    def shutdown(self, wait_ms: int = 3000) -> None:
        """Stop timers, drop queued work and give running tasks a moment to finish before the DB closes."""
        self.reminders.timer.stop()
        if self._cancel_signin:
            self._cancel_signin.set()
        self.pool.clear()
        self.pool.waitForDone(wait_ms)

    def auto_refresh_timer(self, parent) -> QTimer:
        t = QTimer(parent)
        t.setInterval(EMAIL_CACHE_TTL_MIN * 60 * 1000)
        t.timeout.connect(lambda: self.state == ConnectionState.CONNECTED and self.sync())
        t.start()
        return t
