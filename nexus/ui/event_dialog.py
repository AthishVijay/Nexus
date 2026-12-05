"""Review-and-confirm dialog for creating a Google Calendar event. Nothing is written until the user confirms."""
from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import (QCheckBox, QDateTimeEdit, QDialog, QFormLayout, QHBoxLayout, QLineEdit,
                               QPlainTextEdit, QVBoxLayout)

from ..integrations.google_calendar import event_params
from .theme import C
from .widgets.common import button, icon_label, label


def _qdt(d: datetime) -> QDateTime:
    return QDateTime(d.replace(second=0, microsecond=0, tzinfo=None))


class EventDialog(QDialog):
    def __init__(self, parent, account: str, tz_label: str, title: str = "", start: datetime | None = None,
                 end: datetime | None = None, all_day: bool | None = None, location: str = "", description: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Add to Google Calendar")
        self.setMinimumWidth(500)
        start = start or (datetime.now() + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
        # a date with no time (09:00 placeholder from date detection) defaults to all-day
        if all_day is None:
            all_day = False
        end = end or (start if all_day else start + timedelta(hours=1))

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(14)
        lay.addWidget(label("Add to Google Calendar", "h2"))
        note = QHBoxLayout()
        note.addWidget(icon_label("shield", C["warning"], 14), 0, Qt.AlignTop)
        note.addWidget(label(f"This creates a new event in {account or 'your connected Google Calendar'} "
                             f"(primary calendar). Times are in {tz_label}. Review it before confirming.",
                             "muted", wrap=True), 1)
        lay.addLayout(note)

        f = QFormLayout()
        f.setSpacing(10)
        self.title = QLineEdit(title)
        self.title.setPlaceholderText("Event title")
        f.addRow(label("Title", "muted"), self.title)
        self.all_day = QCheckBox("All-day event")
        self.all_day.setChecked(all_day)
        f.addRow(label("", "muted"), self.all_day)
        self.start = QDateTimeEdit(_qdt(start))
        self.end = QDateTimeEdit(_qdt(end))
        for w in (self.start, self.end):
            w.setCalendarPopup(True)
        f.addRow(label("Starts", "muted"), self.start)
        f.addRow(label("Ends", "muted"), self.end)
        self.location = QLineEdit(location)
        self.location.setPlaceholderText("Optional")
        f.addRow(label("Location", "muted"), self.location)
        self.desc = QPlainTextEdit(description)
        self.desc.setFixedHeight(90)
        f.addRow(label("Notes", "muted"), self.desc)
        lay.addLayout(f)
        self.error = label("")
        self.error.setStyleSheet(f"color:{C['danger']};")
        self.error.setWordWrap(True)
        lay.addWidget(self.error)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = button("Cancel", "ghost")
        cancel.clicked.connect(self.reject)
        self.ok = button("Add to Google Calendar", "primary", "calendar")
        self.ok.clicked.connect(self._confirm)
        btns.addWidget(cancel)
        btns.addWidget(self.ok)
        lay.addLayout(btns)
        self.all_day.toggled.connect(self._mode)
        self.start.dateTimeChanged.connect(self._keep_order)
        self._mode(all_day)

    def _mode(self, all_day: bool):
        fmt = "ddd dd MMM yyyy" if all_day else "ddd dd MMM yyyy  HH:mm"
        self.start.setDisplayFormat(fmt)
        self.end.setDisplayFormat(fmt)

    def _keep_order(self, qdt):
        if self.end.dateTime() < qdt:
            self.end.setDateTime(qdt if self.all_day.isChecked() else qdt.addSecs(3600))

    def values(self) -> dict:
        s = self.start.dateTime().toPython().replace(second=0, microsecond=0)
        e = self.end.dateTime().toPython().replace(second=0, microsecond=0)
        if self.all_day.isChecked():
            s, e = s.replace(hour=0, minute=0), e.replace(hour=0, minute=0)
        return {"title": self.title.text().strip(), "start": s, "end": e, "all_day": self.all_day.isChecked(),
                "location": self.location.text().strip(), "description": self.desc.toPlainText().strip()}

    def _confirm(self):
        v = self.values()
        try:  # same validation the request uses
            event_params(v["title"], v["start"], v["end"], v["all_day"], None, v["location"], v["description"])
        except ValueError as e:
            self.error.setText(str(e))
            return
        self.accept()
