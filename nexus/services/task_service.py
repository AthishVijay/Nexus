"""Task operations used by the UI and by approved AI/email suggestions."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from ..database.models import Task
from ..database.repositories import TaskRepo


class TaskService:
    def __init__(self, repo: TaskRepo):
        self.repo = repo

    def create(self, title: str, description: str = "", priority: str = "medium",
               due: Optional[datetime] = None, source: str = "manual") -> Task:
        return self.repo.add(Task(id=None, title=title, description=description, priority=priority,
                                  due=due, source=source))

    def update(self, task: Task) -> None:
        self.repo.update(task)

    def toggle(self, task_id: int, done: bool) -> None:
        self.repo.set_completed(task_id, done)

    def delete(self, task_id: int) -> None:
        self.repo.delete(task_id)

    def list(self, view: str = "pending", text: str = "", priority: str = "") -> list[Task]:
        return self.repo.search(text=text, view=view, priority=priority)

    def counts(self) -> dict:
        tasks = self.repo.all()
        now = datetime.now()
        return {
            "pending": sum(1 for t in tasks if not t.completed),
            "overdue": sum(1 for t in tasks if t.overdue),
            "today": sum(1 for t in tasks if not t.completed and t.due and t.due.date() == now.date()),
            "completed": sum(1 for t in tasks if t.completed),
        }
