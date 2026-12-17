"""Request and response models for tasks."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from pydantic import BaseModel, Field, StrictStr, field_validator

from taskboard50_api.tasks.store import Task

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class TaskCreate(BaseModel):
    """Body of POST /tasks."""

    title: StrictStr = Field(min_length=1, max_length=200)
    due_date: date | None = None

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, value: str) -> str:
        if value.strip() == "":
            msg = "title must not be only whitespace"
            raise ValueError(msg)
        if "\x00" in value:
            msg = "title must not contain NUL characters"
            raise ValueError(msg)
        return value

    @field_validator("due_date", mode="before")
    @classmethod
    def _due_date_iso(cls, value: Any) -> date | None:  # noqa: ANN401
        if value is None:
            return None
        if isinstance(value, str) and _ISO_DATE.fullmatch(value):
            try:
                return date.fromisoformat(value)
            except ValueError:
                pass
        msg = "due_date must be a calendar date in YYYY-MM-DD format"
        raise ValueError(msg)


class TaskOut(BaseModel):
    """A task in responses."""

    id: int
    title: str
    due_date: date | None

    @classmethod
    def from_task(cls, task: Task) -> TaskOut:
        """Build the response model from a stored task."""
        return cls(id=task.id, title=task.title, due_date=task.due_date)
