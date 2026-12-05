"""Task manager page and editor dialog."""
from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import QDateTime, Qt, QTime
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDateTimeEdit, QDialog, QFormLayout, QHBoxLayout,
                               QLineEdit, QMessageBox, QPlainTextEdit, QVBoxLayout, QWidget)

from ..database.models import PRIORITIES, PRIORITY_LABELS, Task
from .theme import C
from .widgets.common import EmptyState, GlassPanel, button, clear_layout, label
from .widgets.page import Page
from .widgets.rows import TaskRow


class TaskDialog(QDialog):
    def __init__(self, parent=None, task: Task | None = None, title: str = "", due: datetime | None = None,
                 description: str = "", heading: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Edit task" if task else "New task")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(14)
        lay.addWidget(label(heading or ("Edit task" if task else "New task"), "h2"))
        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignRight)
        self.title = QLineEdit(task.title if task else title)
        self.title.setPlaceholderText("What needs doing?")
        form.addRow(label("Title", "muted"), self.title)
        self.priority = QComboBox()
        for p in PRIORITIES:
            self.priority.addItem(PRIORITY_LABELS[p], p)
        self.priority.setCurrentIndex(PRIORITIES.index(task.priority if task else "medium"))
        form.addRow(label("Priority", "muted"), self.priority)
        dl = QHBoxLayout()
        self.has_due = QCheckBox("Due")
        existing_due = task.due if task else due
        self.has_due.setChecked(bool(existing_due))
        self.due = QDateTimeEdit()
        self.due.setCalendarPopup(True)
        self.due.setDisplayFormat("ddd dd MMM yyyy  HH:mm")
        d = existing_due or (datetime.now() + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
        self.due.setDateTime(QDateTime(d.replace(second=0, microsecond=0, tzinfo=None)))
        self.due.setEnabled(self.has_due.isChecked())
        self.has_due.toggled.connect(self.due.setEnabled)
        dl.addWidget(self.has_due)
        dl.addWidget(self.due, 1)
        form.addRow(label("Due date", "muted"), dl)
        self.desc = QPlainTextEdit(task.description if task else description)
        self.desc.setPlaceholderText("Notes (optional)")
        self.desc.setFixedHeight(96)
        form.addRow(label("Notes", "muted"), self.desc)
        lay.addLayout(form)
        self.error = label("", "")
        self.error.setStyleSheet(f"color:{C['danger']};")
        lay.addWidget(self.error)
        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = button("Cancel", "ghost")
        cancel.clicked.connect(self.reject)
        save = button("Save task", "primary", "check")
        save.setDefault(True)
        save.clicked.connect(self._accept)
        btns.addWidget(cancel)
        btns.addWidget(save)
        lay.addLayout(btns)
        self.title.setFocus()

    def _accept(self):
        if not self.title.text().strip():
            self.error.setText("Give the task a title.")
            return
        self.accept()

    def values(self) -> dict:
        due = None
        if self.has_due.isChecked():
            due = self.due.dateTime().toPython().replace(second=0, microsecond=0)
        return {"title": self.title.text().strip(), "description": self.desc.toPlainText().strip(),
                "priority": self.priority.currentData(), "due": due}


def confirm(parent, title: str, text: str, ok: str = "Delete", danger: bool = True) -> bool:
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    box.setIcon(QMessageBox.Warning if danger else QMessageBox.Question)
    yes = box.addButton(ok, QMessageBox.AcceptRole)
    yes.setProperty("kind", "danger" if danger else "primary")
    box.addButton("Cancel", QMessageBox.RejectRole)
    box.exec()
    return box.clickedButton() is yes


class TasksPage(Page):
    VIEWS = [("pending", "All open"), ("today", "Today"), ("upcoming", "Upcoming"), ("overdue", "Overdue"),
             ("completed", "Completed")]

    def __init__(self, core):
        super().__init__("Tasks", "Your priorities, stored locally on this computer.", eyebrow="Focus")
        self.core = core
        add = button("New task", "primary", "plus")
        add.clicked.connect(self.new_task)
        self.add_action(add)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.view_group = QButtonGroup(self)
        self.view_btns = {}
        for key, text in self.VIEWS:
            b = button(text, "chip", checkable=True)
            b.clicked.connect(self.refresh)
            self.view_group.addButton(b)
            self.view_btns[key] = b
            bar.addWidget(b)
        self.view_btns["pending"].setChecked(True)
        bar.addStretch(1)
        self.prio = QComboBox()
        self.prio.addItem("Any priority", "")
        for p in PRIORITIES:
            self.prio.addItem(PRIORITY_LABELS[p], p)
        self.prio.currentIndexChanged.connect(self.refresh)
        bar.addWidget(self.prio)
        self.search = QLineEdit()
        self.search.setProperty("role", "search")
        self.search.setPlaceholderText("Search tasks…")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(240)
        self.search.textChanged.connect(self.refresh)
        bar.addWidget(self.search)
        self.body_lay.addLayout(bar)

        self.panel = GlassPanel(padding=14)
        self.list_lay = QVBoxLayout()
        self.list_lay.setSpacing(2)
        self.panel.lay.addLayout(self.list_lay)
        self.body_lay.addWidget(self.panel)
        self.body_lay.addStretch(1)

    def current_view(self) -> str:
        for k, b in self.view_btns.items():
            if b.isChecked():
                return k
        return "pending"

    def refresh(self):
        counts = self.core.tasks.counts()
        labels = {"pending": counts["pending"], "today": counts["today"], "overdue": counts["overdue"],
                  "completed": counts["completed"]}
        for key, text in self.VIEWS:
            n = labels.get(key)
            self.view_btns[key].setText(f"{text}  {n}" if n else text)
        tasks = self.core.tasks.list(self.current_view(), self.search.text(), self.prio.currentData() or "")
        clear_layout(self.list_lay)
        if not tasks:
            filtered = bool(self.search.text() or self.prio.currentData())
            msgs = {
                "pending": ("No open tasks", "Add a task, or approve a suggestion from an email."),
                "today": ("Nothing due today", "Tasks with today's due date show up here."),
                "upcoming": ("Nothing upcoming", "Tasks due after today show up here."),
                "overdue": ("Nothing overdue", "You're on top of things."),
                "completed": ("No completed tasks yet", "Tick a task off and it lands here."),
            }
            t, m = ("No matches", "Try a different search or priority.") if filtered else msgs[self.current_view()]
            es = EmptyState("check-circle", t, m, "" if filtered or self.current_view() == "completed" else "New task")
            es.action.connect(self.new_task)
            self.list_lay.addWidget(es)
            return
        for t in tasks:
            row = TaskRow(t)
            row.toggled.connect(self._toggle)
            row.edit.connect(self.edit_task)
            row.clicked.connect(self.edit_task)
            row.delete.connect(self.delete_task)
            self.list_lay.addWidget(row)

    def new_task(self):
        dlg = TaskDialog(self)
        if dlg.exec():
            self.core.tasks.create(**dlg.values())
            self.core.tasks_changed.emit()
            self.core.toast.emit("Task added.", "success")

    def edit_task(self, t: Task):
        dlg = TaskDialog(self, task=t)
        if dlg.exec():
            v = dlg.values()
            t.title, t.description, t.priority, t.due = v["title"], v["description"], v["priority"], v["due"]
            self.core.tasks.update(t)
            self.core.tasks_changed.emit()

    def delete_task(self, t: Task):
        if confirm(self, "Delete task", f"Delete “{t.title}”? This can't be undone."):
            self.core.tasks.delete(t.id)
            self.core.tasks_changed.emit()
            self.core.toast.emit("Task deleted.", "info")

    def _toggle(self, t: Task, done: bool):
        self.core.tasks.toggle(t.id, done)
        self.core.tasks_changed.emit()
