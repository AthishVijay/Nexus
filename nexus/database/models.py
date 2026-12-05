"""Plain data models shared across layers."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

PRIORITIES = ["low", "medium", "high", "urgent"]
PRIORITY_LABELS = {"low": "Low", "medium": "Medium", "high": "High", "urgent": "Urgent"}
EMAIL_CATEGORIES = ["Important", "College", "Personal", "Finance", "Projects", "Notifications", "Other"]


@dataclass
class Task:
    id: Optional[int]
    title: str
    description: str = ""
    priority: str = "medium"
    due: Optional[datetime] = None
    completed: bool = False
    completed_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    source: str = "manual"  # manual | email-suggestion

    @property
    def overdue(self) -> bool:
        return bool(self.due and not self.completed and self.due < datetime.now())


@dataclass
class Email:
    id: str
    thread_id: str
    sender_name: str
    sender_email: str
    subject: str
    snippet: str
    received: Optional[datetime]
    unread: bool
    important: bool
    labels: list[str] = field(default_factory=list)
    url: str = ""
    category: str = "Other"
    body: str = ""  # held in memory only, never cached to disk

    @property
    def sender_display(self) -> str:
        return self.sender_name or self.sender_email or "Unknown sender"


@dataclass
class Event:
    id: str
    title: str
    start: Optional[datetime]
    end: Optional[datetime]
    all_day: bool = False
    location: str = ""
    description: str = ""
    meeting_link: str = ""
    html_link: str = ""
    calendar: str = "primary"
    status: str = "confirmed"
    organizer: str = ""
