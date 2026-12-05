"""Three-pane read-only inbox."""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLineEdit, QScrollArea, QSplitter, QVBoxLayout,
                               QWidget)

from ..database.models import EMAIL_CATEGORIES, Email
from ..integrations.base import ConnectionState
from ..integrations.gmail import suggest_actions
from .theme import C, CATEGORY_COLORS
from .widgets.common import (Avatar, Badge, Dot, EmptyState, GlassPanel, Spinner, button, clear_layout, hline,
                             icon_label, label)
from .widgets.page import Page
from .widgets.rows import EmailRow

FOLDERS = [("all", "Inbox", "inbox"), ("unread", "Unread", "mail"), ("important", "Important", "flag")]


class InboxPage(Page):
    def __init__(self, core):
        super().__init__("Inbox", "Read-only view of your recent Gmail.", scroll=False, eyebrow="Gmail")
        self.core = core
        self.folder = "all"
        self.selected: Email | None = None
        self.search_results: list[Email] | None = None
        self.summary_cache: dict[str, dict] = {}
        rb = button("Refresh", "", "refresh")
        rb.clicked.connect(core.sync)
        self.add_action(rb)

        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(14)
        split.setChildrenCollapsible(False)

        # left: folders
        left = GlassPanel(padding=12, shadow=False)
        left.setMinimumWidth(190)
        left.setMaximumWidth(240)
        self.folder_group = QButtonGroup(self)
        self.folder_btns = {}
        left.lay.setSpacing(2)
        left.lay.addWidget(label("MAILBOX", "eyebrow"))
        for key, text, ic in FOLDERS:
            self._folder_btn(left.lay, key, text, ic)
        left.lay.addSpacing(10)
        left.lay.addWidget(label("CATEGORIES", "eyebrow"))
        for cat in EMAIL_CATEGORIES:
            self._folder_btn(left.lay, f"cat:{cat}", cat, None, CATEGORY_COLORS.get(cat))
        left.lay.addStretch(1)
        ro = QHBoxLayout()
        ro.addWidget(icon_label("shield", C["success"], 13))
        ro.addWidget(label("Mail is read-only", "faint"))
        ro.addStretch(1)
        left.lay.addLayout(ro)
        self.folder_btns["all"].setChecked(True)
        split.addWidget(left)

        # center: list
        center = GlassPanel(padding=12, shadow=False)
        center.setMinimumWidth(340)
        sb = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setProperty("role", "search")
        self.search.setPlaceholderText("Search loaded mail, or press Enter to search Gmail…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._on_search_text)
        self.search.returnPressed.connect(self._search_gmail)
        sb.addWidget(self.search, 1)
        self.spinner = Spinner(16)
        self.spinner.hide()
        sb.addWidget(self.spinner)
        center.lay.addLayout(sb)
        self.list_title = label("", "faint")
        center.lay.addWidget(self.list_title)
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        holder = QWidget()
        self.list_lay = QVBoxLayout(holder)
        self.list_lay.setContentsMargins(0, 0, 4, 0)
        self.list_lay.setSpacing(1)
        self.list_lay.addStretch(1)
        sa.setWidget(holder)
        center.lay.addWidget(sa, 1)
        split.addWidget(center)

        # right: detail
        self.detail = GlassPanel(padding=22, shadow=False, elevated=True)
        self.detail.setMinimumWidth(360)
        dsa = QScrollArea()
        dsa.setWidgetResizable(True)
        dsa.setFrameShape(QFrame.NoFrame)
        dsa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        dh = QWidget()
        self.detail_lay = QVBoxLayout(dh)
        self.detail_lay.setContentsMargins(0, 0, 6, 0)
        self.detail_lay.setSpacing(12)
        dsa.setWidget(dh)
        self.detail.lay.addWidget(dsa)
        split.addWidget(self.detail)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setStretchFactor(2, 1)
        split.setSizes([210, 480, 460])
        self.body_lay.addWidget(split, 1)
        self._show_detail(None)

    def _folder_btn(self, lay, key, text, ic, dot_color=None):
        b = button(text, "ghost", ic or "", C["text2"], checkable=True)
        b.setStyleSheet("QPushButton{text-align:left; padding:7px 10px; border-radius:7px;}"
                        "QPushButton:checked{background: rgba(54,139,255,0.16); color:#EDF5FF; font-weight:600;}")
        b.clicked.connect(lambda: self._set_folder(key))
        self.folder_group.addButton(b)
        self.folder_btns[key] = b
        if dot_color:
            row = QHBoxLayout()
            row.setContentsMargins(10, 0, 0, 0)
            row.setSpacing(0)
            row.addWidget(Dot(dot_color, 7))
            row.addWidget(b, 1)
            lay.addLayout(row)
        else:
            lay.addWidget(b)
        b._base_text = text

    def _set_folder(self, key):
        self.folder = key
        self.search_results = None
        self._render_list()

    def _on_search_text(self, _):
        if not self.search.text():
            self.search_results = None
        self._render_list()

    def _search_gmail(self):
        q = self.search.text().strip()
        if not q:
            return
        if self.core.state != ConnectionState.CONNECTED:
            self.core.toast.emit("Connect Gmail to search your whole mailbox. Showing matches in loaded mail.", "warning")
            return
        self.spinner.start()

        def done(results):
            self.spinner.stop()
            self.search_results = results
            self._render_list()

        def fail(e):
            self.spinner.stop()
            self.core.toast.emit(f"Gmail search failed: {e}", "error")

        self.core.run(lambda: self.core.gmail.search(q), done, fail)

    def _filtered(self) -> list[Email]:
        if self.search_results is not None:
            return self.search_results
        emails = self.core.emails
        f = self.folder
        if f == "unread":
            emails = [e for e in emails if e.unread]
        elif f == "important":
            emails = [e for e in emails if e.important]
        elif f.startswith("cat:"):
            emails = [e for e in emails if e.category == f[4:]]
        q = self.search.text().strip().lower()
        if q:
            emails = [e for e in emails if q in f"{e.sender_display} {e.sender_email} {e.subject} {e.snippet}".lower()]
        return emails

    def refresh(self):
        emails = self.core.emails
        counts = {"all": len(emails), "unread": sum(e.unread for e in emails),
                  "important": sum(e.important for e in emails)}
        for c in EMAIL_CATEGORIES:
            counts[f"cat:{c}"] = sum(e.category == c for e in emails)
        for k, b in self.folder_btns.items():
            n = counts.get(k, 0)
            b.setText(f"  {b._base_text}" + (f"   {n}" if n else ""))
        last = self.core.repos.sync.get("gmail")["last_success"]
        self.subtitle.setText("Read-only view of your recent Gmail" +
                              (f" · synced {last:%d %b %H:%M}" if last else "") +
                              (f" · {self.core.accounts.get('gmail')}" if self.core.accounts.get("gmail") else ""))
        self._render_list()
        if self.selected:
            fresh = next((e for e in emails if e.id == self.selected.id), self.selected)
            self._show_detail(fresh)

    def _render_list(self):
        clear_layout(self.list_lay)
        emails = self._filtered()
        if self.search_results is not None:
            self.list_title.setText(f"{len(emails)} Gmail results for “{self.search.text()}”")
        else:
            name = dict((k, t) for k, t, _ in FOLDERS).get(self.folder, self.folder.replace("cat:", ""))
            self.list_title.setText(f"{name} · {len(emails)} message{'s' if len(emails) != 1 else ''}")
        if not emails:
            if not self.core.emails and not self.core.has_credentials():
                es = EmptyState("inbox", "Your inbox lives here", "Connect Zapier to bring in recent Gmail, read-only.",
                                "Connect Zapier")
                es.action.connect(lambda: self.window().navigate("settings"))
            else:
                es = EmptyState("inbox", "Nothing here", "No messages match this view.")
            self.list_lay.addWidget(es)
            self.list_lay.addStretch(1)
            return
        for e in emails[:200]:
            row = EmailRow(e)
            row.clicked.connect(self._show_detail)
            if self.selected and e.id == self.selected.id:
                row.setStyleSheet("#Row{border-radius:10px; background: rgba(54,139,255,0.14);}")
            self.list_lay.addWidget(row)
        self.list_lay.addStretch(1)

    def select_email(self, e: Email):
        self.folder_btns["all"].setChecked(True)
        self.folder = "all"
        self.search_results = None
        self.search.clear()
        self._show_detail(e)
        self._render_list()

    def _show_detail(self, e: Email | None):
        prev = self.selected
        self.selected = e
        clear_layout(self.detail_lay)
        if e is None:
            self.detail_lay.addWidget(EmptyState("mail", "Select a message",
                                                 "Pick an email to see details, a summary and suggested actions."))
            self.detail_lay.addStretch(1)
            return
        if prev is None or prev.id != e.id:
            self._render_list()
        head = QHBoxLayout()
        head.addWidget(Badge(e.category, CATEGORY_COLORS.get(e.category, C["text2"])))
        if e.unread:
            head.addWidget(Badge("Unread", C["electric"]))
        if e.important:
            head.addWidget(Badge("Important", C["warning"]))
        head.addStretch(1)
        if e.url:
            ob = button("Open in Gmail", "ghost", "external")
            ob.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(e.url)))
            head.addWidget(ob)
        self.detail_lay.addLayout(head)
        subj = label(e.subject, "h2", wrap=True, selectable=True)
        self.detail_lay.addWidget(subj)
        sender = QHBoxLayout()
        sender.setSpacing(10)
        sender.addWidget(Avatar(e.sender_display, 38))
        sc = QVBoxLayout()
        sc.setSpacing(0)
        sc.addWidget(label(e.sender_display, "h3"))
        sc.addWidget(label(e.sender_email, "faint", selectable=True))
        sender.addLayout(sc, 1)
        sender.addWidget(label(e.received.strftime("%a %d %b %Y, %H:%M") if e.received else "", "faint"), 0, Qt.AlignTop)
        self.detail_lay.addLayout(sender)
        self.detail_lay.addWidget(hline())

        # summary
        sh = QHBoxLayout()
        sh.addWidget(icon_label("sparkle", C["cyan"], 15))
        sh.addWidget(label("Summary", "h3"))
        sh.addStretch(1)
        self.detail_lay.addLayout(sh)
        self.summary_box = QVBoxLayout()
        self.summary_box.setSpacing(8)
        self.detail_lay.addLayout(self.summary_box)
        cached = self.summary_cache.get(e.id)
        if cached:
            self._render_summary(e, cached)
        elif self.core.provider.configured:
            sb = button("Summarize with Claude", "", "sparkle", C["cyan"])
            sb.clicked.connect(lambda: self._summarize(e))
            self.summary_box.addWidget(sb, 0, Qt.AlignLeft)
            self._render_actions(e, suggest_actions(e), heuristic=True)
        else:
            self.summary_box.addWidget(label(e.snippet or "(no preview available)", "muted", wrap=True, selectable=True))
            self.summary_box.addWidget(label("AI summaries are off. Add an Anthropic API key in Settings → AI.", "faint", wrap=True))
            self._render_actions(e, suggest_actions(e), heuristic=True)

        # body
        self.detail_lay.addWidget(hline())
        self.detail_lay.addWidget(label("Message", "h3"))
        if e.body:
            body = label(e.body[:6000], "muted", wrap=True, selectable=True)
            body.setTextFormat(Qt.PlainText)
            self.detail_lay.addWidget(body)
        else:
            self.detail_lay.addWidget(label(e.snippet or "", "muted", wrap=True, selectable=True))
            self.detail_lay.addWidget(label("Only a preview is stored on disk. Refresh to load the full text into memory.",
                                            "faint", wrap=True))
        self.detail_lay.addStretch(1)

    def _summarize(self, e: Email):
        clear_layout(self.summary_box)
        sp = Spinner(16)
        sp.start()
        row = QHBoxLayout()
        row.addWidget(sp)
        row.addWidget(label("Claude is reading this email…", "faint"))
        row.addStretch(1)
        self.summary_box.addLayout(row)

        def done(res):
            self.summary_cache[e.id] = res
            if self.selected and self.selected.id == e.id:
                self._show_detail(e)

        def fail(err):
            self.core.toast.emit(str(err), "error")
            if self.selected and self.selected.id == e.id:
                self._show_detail(e)

        self.core.run(lambda: self.core.assistant.summarize_email(e), done, fail)

    def _render_summary(self, e: Email, res: dict):
        self.summary_box.addWidget(label(res["summary"], "", wrap=True, selectable=True))
        self._render_actions(e, res["actions"], heuristic=False)

    def _render_actions(self, e: Email, actions: list[dict], heuristic: bool):
        if not actions:
            return
        self.summary_box.addSpacing(4)
        t = label("SUGGESTED ACTIONS" + (" · detected dates" if heuristic else " · by Claude"), "eyebrow")
        self.summary_box.addWidget(t)
        for a in actions:
            card = QFrame()
            card.setStyleSheet("QFrame{background: rgba(54,139,255,0.07); border:1px solid #23415F; border-radius:9px;}"
                               "QLabel{border:none; background:transparent;}")
            cl = QHBoxLayout(card)
            cl.setContentsMargins(12, 10, 10, 10)
            col = QVBoxLayout()
            col.setSpacing(2)
            col.addWidget(label(a["title"], "h3", wrap=True))
            meta = a.get("reason", "") or (f"Due {a['due']:%a %d %b %Y}" if a.get("due") else "")
            col.addWidget(label(meta, "faint", wrap=True))
            cl.addLayout(col, 1)
            bcol = QVBoxLayout()
            bcol.setSpacing(6)
            b = button("Create task", "", "plus")
            b.setToolTip("Review and approve before anything is saved")
            b.clicked.connect(lambda _=False, a=a: self._approve_task(e, a))
            bcol.addWidget(b)
            cb = button("Add to calendar", "", "calendar")
            cb.setToolTip("Review the event, then confirm to add it to Google Calendar")
            cb.clicked.connect(lambda _=False, a=a: self._approve_event(e, a))
            bcol.addWidget(cb)
            cl.addLayout(bcol)
            self.summary_box.addWidget(card)

    def _approve_task(self, e: Email, a: dict):
        from .tasks import TaskDialog
        desc = f"From email: {e.subject}\nSender: {e.sender_display} <{e.sender_email}>" + (f"\n{e.url}" if e.url else "")
        dlg = TaskDialog(self, title=a["title"], due=a.get("due"), description=desc, heading="Approve suggested task")
        if dlg.exec():
            self.core.tasks.create(**dlg.values(), source="email-suggestion")
            self.core.tasks_changed.emit()
            self.core.toast.emit("Task created from email.", "success")

    def _approve_event(self, e: Email, a: dict):
        from .event_dialog import EventDialog
        if self.core.state != ConnectionState.CONNECTED:
            self.core.toast.emit("Connect Google Calendar first (Settings → Integrations).", "warning")
            return
        desc = f"From email: {e.subject}\nSender: {e.sender_display} <{e.sender_email}>" + (f"\n{e.url}" if e.url else "")
        dlg = EventDialog(self, self.core.accounts.get("calendar", ""), self.core.timezone_label(),
                          title=a["title"], start=a.get("due"), end=a.get("end"),
                          all_day=a.get("all_day"), description=desc)
        if dlg.exec():  # the user reviewed and pressed "Add to Google Calendar"
            self.core.create_event(**dlg.values())
