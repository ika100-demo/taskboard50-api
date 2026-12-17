"""In-memory task store."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import date
from typing import Final

MAX_TASKS: Final = 10_000


@dataclass(frozen=True)
class Task:
    """A stored task."""

    id: int
    title: str
    due_date: date | None


class TaskLimitReachedError(Exception):
    """Raised when the store already holds the maximum number of tasks."""


class TaskStore:
    """A process-local, thread-safe list of tasks."""

    def __init__(self, max_tasks: int = MAX_TASKS) -> None:
        self._max_tasks = max_tasks
        self._tasks: list[Task] = []
        self._lock = threading.Lock()

    def create(self, title: str, due_date: date | None) -> Task:
        """Add a task; ids are 1, 2, 3 ... Raise when the limit is reached."""
        with self._lock:
            if len(self._tasks) >= self._max_tasks:
                raise TaskLimitReachedError
            task = Task(id=len(self._tasks) + 1, title=title, due_date=due_date)
            self._tasks.append(task)
            return task

    def list(self) -> list[Task]:
        """Return a copy of all tasks in creation order."""
        with self._lock:
            return self._tasks.copy()

    def __len__(self) -> int:
        return len(self._tasks)


_store = TaskStore()


def get_task_store() -> TaskStore:
    """Return the module-level process store."""
    return _store
