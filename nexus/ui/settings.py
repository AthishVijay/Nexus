"""Settings: General, Integrations, AI, Privacy."""
from __future__ import annotations

import webbrowser
from zoneinfo import available_timezones

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QInputDialog, QLineEdit,
                               QSpinBox, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget)

from ..ai.anthropic_provider import MODELS, AnthropicProvider
from ..config import DATA_DIR, DB_PATH, LOG_PATH
from ..integrations import secrets
from ..integrations.base import ConnectionState
from .sidebar import STATE_COLORS
from .tasks import confirm
from .theme import C
from .widgets.common import Badge, Dot, GlassPanel, SectionHeader, button, clear_layout, hline, icon_label, label
from .widgets.page import Page


def _section(title: str, icon_name: str, desc: str = "") -> GlassPanel:
    p = GlassPanel(padding=22)
    p.lay.setSpacing(14)
    p.lay.addWidget(SectionHeader(title, icon_name))
    if desc:
        p.lay.addWidget(label(desc, "muted", wrap=True))
    return p


def _form() -> QFormLayout:
    f = QFormLayout()
    f.setSpacing(12)
    f.setHorizontalSpacing(24)
    f.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    return f


class SettingsPage(Page):
    TABS = [("general", "General", "settings"), ("integrations", "Integrations", "plug"), ("ai", "AI", "sparkle"),
            ("privacy", "Privacy", "shield")]

    def __init__(self, core):
        super().__init__("Settings", "Preferences, connections and privacy.", eyebrow="NEXUS")
        self.core = core
        s = core.repos.settings
        tabs = QHBoxLayout()
        tabs.setSpacing(8)
        self.tab_group = QButtonGroup(self)
        self.tab_btns = {}
        self.stack = QStackedWidget()
        for i, (key, text, ic) in enumerate(self.TABS):
            b = button(text, "chip", ic, checkable=True)
            b.clicked.connect(lambda _=False, i=i: self.stack.setCurrentIndex(i))
            self.tab_group.addButton(b)
            self.tab_btns[key] = b
            tabs.addWidget(b)
        tabs.addStretch(1)
        self.tab_btns["general"].setChecked(True)
        self.body_lay.addLayout(tabs)
        self.body_lay.addWidget(self.stack)
        self.body_lay.addStretch(1)

        # ---------------- general
        g = QWidget()
        gl = QVBoxLayout(g)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.setSpacing(18)
        p = _section("General", "settings")
        f = _form()
        self.name = QLineEdit(s.get("user_name"))
        self.name.setPlaceholderText("Used in greetings")
        self.name.editingFinished.connect(lambda: (s.set("user_name", self.name.text().strip()), core.data_changed.emit()))
        f.addRow(label("Your name"), self.name)
        theme = QComboBox()
        theme.addItem("Navy Glass (dark)", "navy-glass")
        theme.setEnabled(False)
        theme.setToolTip("Navy Glass is the only theme in this version.")
        f.addRow(label("Theme"), theme)
        self.tz = QComboBox()
        self.tz.setEditable(True)
        self.tz.addItem("Automatic (Google Calendar, else system)", "")
        for z in sorted(available_timezones()):
            if "/" in z and not z.startswith(("Etc/", "SystemV/", "posix/", "right/")):
                self.tz.addItem(z, z)
        idx = self.tz.findData(s.get("timezone"))
        self.tz.setCurrentIndex(max(0, idx))
        self.tz.currentIndexChanged.connect(self._tz_changed)
        f.addRow(label("Timezone"), self.tz)
        self.tz_note = label("", "faint")
        f.addRow(label(""), self.tz_note)
        df = QComboBox()
        for fmt, ex in [("%a, %d %b %Y", "Thu, 04 Dec 2026"), ("%d/%m/%Y", "04/12/2026"), ("%Y-%m-%d", "2026-12-04"),
                        ("%B %d, %Y", "December 04, 2026")]:
            df.addItem(ex, fmt)
        df.setCurrentIndex(max(0, df.findData(s.get("date_format"))))
        df.currentIndexChanged.connect(lambda _: s.set("date_format", df.currentData()))
        f.addRow(label("Date format"), df)
        p.lay.addLayout(f)
        gl.addWidget(p)
        p2 = _section("Startup & notifications", "briefing")
        self.launch_refresh = QCheckBox("Sync Gmail and Calendar when NEXUS starts")
        self.launch_refresh.setChecked(s.get_bool("launch_refresh"))
        self.launch_refresh.toggled.connect(lambda v: s.set("launch_refresh", "1" if v else "0"))
        p2.lay.addWidget(self.launch_refresh)
        self.notify = QCheckBox("Show in-app notifications (briefing ready, sync problems)")
        self.notify.setChecked(s.get_bool("notifications"))
        self.notify.toggled.connect(lambda v: s.set("notifications", "1" if v else "0"))
        p2.lay.addWidget(self.notify)
        self.tray = QCheckBox("Keep NEXUS running in the tray when the window is closed")
        self.tray.setChecked(s.get_bool("close_to_tray"))
        self.tray.toggled.connect(lambda v: s.set("close_to_tray", "1" if v else "0"))
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.setEnabled(False)
            self.tray.setToolTip("No system tray was found, so closing the window quits NEXUS.")
        p2.lay.addWidget(self.tray)
        self.desktop = QCheckBox("Desktop notifications: daily briefing, upcoming meetings, tasks coming due")
        self.desktop.setChecked(s.get_bool("desktop_notifications"))
        self.desktop.toggled.connect(lambda v: (s.set("desktop_notifications", "1" if v else "0"),
                                                self.lead.setEnabled(v), self.test_notify.setEnabled(v)))
        p2.lay.addWidget(self.desktop)
        lr = QHBoxLayout()
        lr.setSpacing(10)
        lr.addWidget(label("Remind me", "muted"))
        self.lead = QSpinBox()
        self.lead.setRange(1, 240)
        self.lead.setSuffix(" min before")
        try:
            self.lead.setValue(int(s.get("reminder_minutes") or 10))
        except ValueError:
            self.lead.setValue(10)
        self.lead.valueChanged.connect(lambda v: s.set("reminder_minutes", str(v)))
        lr.addWidget(self.lead)
        self.test_notify = button("Send a test notification", "ghost", "briefing")
        self.test_notify.clicked.connect(self._test_notification)
        lr.addWidget(self.test_notify)
        lr.addStretch(1)
        p2.lay.addLayout(lr)
        self.lead.setEnabled(self.desktop.isChecked())
        self.test_notify.setEnabled(self.desktop.isChecked())
        p2.lay.addWidget(label("NEXUS syncs, reminds and builds briefings while it's running, including from the tray. "
                               "Quit it from the tray menu to stop everything. Notifications show event and task "
                               "titles on screen.", "faint", wrap=True))
        gl.addWidget(p2)
        gl.addStretch(1)
        self.stack.addWidget(g)

        # ---------------- integrations
        it = QWidget()
        il = QVBoxLayout(it)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(18)
        self.p_zap = _section("Zapier MCP", "plug",
                              "NEXUS signs in to Zapier MCP itself using OAuth. It doesn't use Claude Code's session. "
                              "Gmail and Google Calendar are reached through the Google accounts connected in Zapier. "
                              "Gmail is read-only. The only change NEXUS can make is adding a calendar event you review and confirm.")
        self.zap_box = QVBoxLayout()
        self.zap_box.setSpacing(12)
        self.p_zap.lay.addLayout(self.zap_box)
        il.addWidget(self.p_zap)
        self.p_accts = _section("Accounts", "user")
        self.acct_box = QVBoxLayout()
        self.acct_box.setSpacing(10)
        self.p_accts.lay.addLayout(self.acct_box)
        f2 = _form()
        self.expected = QLineEdit(s.get("expected_google_account"))
        self.expected.setPlaceholderText("e.g. you@gmail.com")
        self.expected.editingFinished.connect(lambda: s.set("expected_google_account", self.expected.text().strip()))
        f2.addRow(label("Expected Google account"), self.expected)
        self.query = QLineEdit(s.get("gmail_query"))
        self.query.editingFinished.connect(lambda: s.set("gmail_query", self.query.text().strip() or s.DEFAULTS["gmail_query"]))
        f2.addRow(label("Gmail sync filter"), self.query)
        self.p_accts.lay.addLayout(f2)
        self.p_accts.lay.addWidget(label("NEXUS warns you if Zapier's connected Google account differs from the expected one. "
                                         "The sync filter uses Gmail search syntax.", "faint", wrap=True))
        il.addWidget(self.p_accts)
        il.addStretch(1)
        self.stack.addWidget(it)

        # ---------------- AI
        ai = QWidget()
        al = QVBoxLayout(ai)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(18)
        p = _section("AI provider", "sparkle",
                     "AI is optional. A Claude.ai subscription doesn't include API access, so NEXUS needs an Anthropic "
                     "API key from platform.claude.com.")
        f = _form()
        self.provider = QComboBox()
        self.provider.addItem("Disabled", "none")
        self.provider.addItem("Anthropic (Claude API)", "anthropic")
        self.provider.setCurrentIndex(max(0, self.provider.findData(s.get("ai_provider"))))
        self.provider.currentIndexChanged.connect(self._provider_changed)
        f.addRow(label("Provider"), self.provider)
        self.model = QComboBox()
        self.model.setEditable(True)
        for m in MODELS:
            self.model.addItem(m)
        self.model.setCurrentText(s.get("ai_model") or MODELS[0])
        self.model.currentTextChanged.connect(lambda t: (s.set("ai_model", t.strip()), core.reload_ai()))
        f.addRow(label("Model"), self.model)
        tone = QComboBox()
        for t in ["concise", "detailed", "friendly", "direct"]:
            tone.addItem(t.title(), t)
        tone.setCurrentIndex(max(0, tone.findData(s.get("ai_tone"))))
        tone.currentIndexChanged.connect(lambda _: (s.set("ai_tone", tone.currentData()), core.reload_ai()))
        f.addRow(label("Assistant style"), tone)
        p.lay.addLayout(f)
        p.lay.addWidget(hline())
        kr = QHBoxLayout()
        kr.setSpacing(10)
        kr.addWidget(icon_label("key", C["electric"], 16))
        self.key_status = label("", "")
        kr.addWidget(self.key_status, 1)
        self.set_key = button("Set API key", "", "key")
        self.set_key.clicked.connect(self._set_key)
        self.test_key = button("Test", "ghost")
        self.test_key.clicked.connect(self._test_key)
        self.rm_key = button("Remove key", "danger")
        self.rm_key.clicked.connect(self._remove_key)
        for w in (self.set_key, self.test_key, self.rm_key):
            kr.addWidget(w)
        p.lay.addLayout(kr)
        link = button("Get an API key at platform.claude.com", "ghost", "external")
        link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://platform.claude.com/settings/keys")))
        p.lay.addWidget(link, 0, Qt.AlignLeft)
        al.addWidget(p)
        al.addStretch(1)
        self.stack.addWidget(ai)

        # ---------------- privacy
        pr = QWidget()
        pl = QVBoxLayout(pr)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(18)
        p = _section("Local data", "database")
        for k, v in [("Database", str(DB_PATH)), ("Log file", str(LOG_PATH)),
                     ("Credentials", f"System keyring ({secrets.backend_name()}), service “nexus-command-center”")]:
            row = QHBoxLayout()
            row.addWidget(label(k, "muted"))
            row.addStretch(1)
            row.addWidget(label(v, "faint", selectable=True))
            p.lay.addLayout(row)
        p.lay.addWidget(label("Stored on disk: tasks, settings, email headers with short previews (kept up to 14 days), "
                              "and calendar events from the synced window. Full email bodies stay in memory only. "
                              "Logs record counts and errors, never email content or secrets.", "faint", wrap=True))
        open_dir = button("Open data folder", "ghost", "external")
        open_dir.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(DATA_DIR))))
        p.lay.addWidget(open_dir, 0, Qt.AlignLeft)
        pl.addWidget(p)
        p = _section("Cache & connections", "shield")
        row = QHBoxLayout()
        clr = button("Clear cached email & calendar data", "danger", "trash", C["danger"])
        clr.clicked.connect(self._clear_cache)
        row.addWidget(clr)
        dis = button("Disconnect Zapier", "danger", "plug", C["danger"])
        dis.clicked.connect(self._disconnect)
        row.addWidget(dis)
        row.addStretch(1)
        p.lay.addLayout(row)
        p.lay.addWidget(label("Your tasks are never deleted by these actions.", "faint"))
        pl.addWidget(p)
        pl.addStretch(1)
        self.stack.addWidget(pr)

    def show_tab(self, key: str):
        keys = [k for k, _, _ in self.TABS]
        self.tab_btns[key].setChecked(True)
        self.stack.setCurrentIndex(keys.index(key))

    # ---- refresh -------------------------------------------------------------
    def refresh(self):
        core = self.core
        self.tz_note.setText(f"Currently: {core.timezone_label()}")
        clear_layout(self.zap_box)
        st = core.state.value
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(Dot(STATE_COLORS.get(st, C["muted"]), 9, glow=True))
        row.addWidget(label(st, "h3"))
        row.addWidget(label(core.state_message, "muted"), 1)
        self.zap_box.addLayout(row)
        if core.client.tools:
            self.zap_box.addWidget(label(f"Server: {core.client.server_info.get('name', 'Zapier MCP')} · "
                                         f"{len(core.client.tools)} tools discovered", "faint"))
        last = core.last_sync()
        self.zap_box.addWidget(label(f"Last synchronization: {last:%d %b %Y %H:%M}" if last else "Never synchronized", "faint"))
        btns = QHBoxLayout()
        btns.setSpacing(8)
        if not secrets.available():
            self.zap_box.addWidget(label("No Secret Service keyring is available, so NEXUS can't store credentials. "
                                         "Install and unlock gnome-keyring or KeePassXC, then restart NEXUS.", "", wrap=True))
        elif not core.has_credentials():
            sb = button("Sign in with Zapier", "primary", "plug")
            sb.clicked.connect(lambda: core.sign_in())
            btns.addWidget(sb)
            tb = button("Use a token instead", "ghost", "key")
            tb.clicked.connect(self._manual_token)
            btns.addWidget(tb)
        else:
            if core.state == ConnectionState.CONNECTING:
                cb = button("Cancel", "ghost")
                cb.clicked.connect(core.cancel_sign_in)
                btns.addWidget(cb)
            if core.missing_actions:
                eb = button("Enable Gmail & Calendar read access", "primary", "shield", "#FFFFFF")
                eb.setToolTip("Asks Zapier to enable only: " + ", ".join(f"{m[2]} · {m[1]}" for m in core.missing_actions))
                eb.clicked.connect(core.enable_required_actions)
                btns.addWidget(eb)
            rb = button("Reconnect", "", "refresh")
            rb.clicked.connect(lambda: core.connect_and_sync())
            btns.addWidget(rb)
            if core.state == ConnectionState.CONNECTED:
                sy = button("Sync now", "", "refresh")
                sy.clicked.connect(core.sync)
                btns.addWidget(sy)
            ri = button("Sign in again", "ghost", "plug")
            ri.clicked.connect(lambda: core.sign_in())
            btns.addWidget(ri)
            db = button("Disconnect", "danger")
            db.clicked.connect(self._disconnect)
            btns.addWidget(db)
        btns.addStretch(1)
        self.zap_box.addLayout(btns)
        if core.missing_actions:
            self.zap_box.addWidget(label(
                "This Zapier MCP connection doesn't have the Gmail/Calendar read actions enabled yet. NEXUS will ask "
                "Zapier to enable only “Find Email”, “Find Events” and “Get Calendar Info”. If Zapier needs your "
                "Google account, it opens a sign-in page.", "faint", wrap=True))

        clear_layout(self.acct_box)
        for key, name, ic in [("gmail", "Gmail", "mail"), ("calendar", "Google Calendar", "calendar")]:
            r = QHBoxLayout()
            r.setSpacing(10)
            r.addWidget(icon_label(ic, C["electric"], 16))
            r.addWidget(label(name, "h3"))
            r.addStretch(1)
            acct = core.accounts.get(key)
            sync = core.repos.sync.get(key)
            if acct:
                r.addWidget(label(acct, "muted"))
                r.addWidget(Badge("Connected", C["success"]))
            elif core.state == ConnectionState.CONNECTED or core.missing_actions:
                missing = any((m[2] == name) for m in core.missing_actions)
                r.addWidget(Badge("Read access not enabled" if missing else "Connected", C["warning"] if missing else C["success"]))
            else:
                r.addWidget(Badge("Not connected", C["muted"]))
            self.acct_box.addLayout(r)
            if sync["last_error"]:
                self.acct_box.addWidget(label(f"Last error: {sync['last_error']}", "faint", wrap=True))
            elif sync["last_success"]:
                self.acct_box.addWidget(label(f"Synced {sync['last_success']:%d %b %H:%M}", "faint"))

        has_key = bool(AnthropicProvider.api_key())
        self.key_status.setText("API key saved in keyring" if has_key else "No API key set")
        self.key_status.setStyleSheet(f"color:{C['success'] if has_key else C['text2']};")
        self.test_key.setEnabled(has_key)
        self.rm_key.setEnabled(has_key)
        enabled = self.provider.currentData() == "anthropic"
        self.model.setEnabled(enabled)

    # ---- handlers -------------------------------------------------------------
    def _tz_changed(self, _):
        val = self.tz.currentData() if self.tz.currentData() is not None else self.tz.currentText()
        self.core.repos.settings.set("timezone", val or "")
        self.core.toast.emit("Timezone updated. Sync again to re-time events.", "info")
        self.refresh()
        self.core.sync() if self.core.state == ConnectionState.CONNECTED else None

    def _test_notification(self):
        if not self.core.notify("NEXUS notifications work", "Meeting and task reminders will look like this."):
            self.core.toast.emit("Couldn't show a desktop notification (is a notification daemon running?).", "warning")

    def _provider_changed(self, _):
        self.core.repos.settings.set("ai_provider", self.provider.currentData())
        self.core.reload_ai()
        self.refresh()

    def _set_key(self):
        key, ok = QInputDialog.getText(self, "Anthropic API key", "Paste your API key (stored in the system keyring):",
                                       QLineEdit.Password)
        if not ok or not key.strip():
            return
        try:
            secrets.set(secrets.ANTHROPIC_KEY, key.strip())
        except Exception as e:
            self.core.toast.emit(f"Couldn't save the key: {e}", "error")
            return
        if self.provider.currentData() != "anthropic":
            self.provider.setCurrentIndex(self.provider.findData("anthropic"))
        self.core.reload_ai()
        self.core.toast.emit("API key saved to your keyring.", "success")
        self.refresh()

    def _test_key(self):
        prov = AnthropicProvider(model=self.model.currentText().strip() or None)
        self.core.run(prov.test, lambda r: self.core.toast.emit(f"Claude API works ({prov.model}).", "success"),
                      lambda e: self.core.toast.emit(str(e), "error"), busy="Testing Claude API…")

    def _remove_key(self):
        if confirm(self, "Remove API key", "Remove the Anthropic API key from your keyring? AI features will turn off.",
                   ok="Remove"):
            self.core.remove_ai_key()
            self.provider.setCurrentIndex(0)
            self.refresh()

    def _manual_token(self):
        tok, ok = QInputDialog.getText(
            self, "Zapier MCP token",
            "If your Zapier MCP server gives you a bearer token for other clients,\npaste it here. It's stored in the system keyring.",
            QLineEdit.Password)
        if ok and tok.strip():
            self.core.use_manual_token(tok.strip())

    def _clear_cache(self):
        if confirm(self, "Clear cached data", "Remove cached email headers, previews and calendar events from this "
                   "computer? Your tasks and settings stay.", ok="Clear cache"):
            self.core.clear_cache()

    def _disconnect(self):
        if confirm(self, "Disconnect Zapier", "Sign NEXUS out of Zapier and remove its tokens from the keyring? "
                   "Your Zapier account and the Google connections in it aren't affected.", ok="Disconnect"):
            self.core.disconnect()
