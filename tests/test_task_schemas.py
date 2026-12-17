"""Unit tests for the task request and response models."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError

from taskboard50_api.tasks.schemas import TaskCreate, TaskOut
from taskboard50_api.tasks.store import Task


def test_valid_with_and_without_due_date() -> None:
    assert TaskCreate.model_validate({"title": " x "}).due_date is None
    assert TaskCreate.model_validate({"title": " x "}).title == " x "
    assert TaskCreate.model_validate({"title": "x", "due_date": None}).due_date is None
    dated = TaskCreate.model_validate({"title": "x", "due_date": "2027-01-15"})
    assert dated.due_date == date(2027, 1, 15)
    assert TaskCreate.model_validate({"title": "x" * 200}).title == "x" * 200


def test_unknown_fields_ignored() -> None:
    assert TaskCreate.model_validate({"title": "x", "other": 1}).title == "x"


@pytest.mark.parametrize("title", [123, "", "   ", "x" * 201, None])
def test_bad_title(title: Any) -> None:
    with pytest.raises(ValidationError) as exc:
        TaskCreate.model_validate({"title": title})
    assert exc.value.errors()[0]["loc"] == ("title",)


def test_nul_in_title_is_rejected() -> None:
    with pytest.raises(ValidationError) as exc:
        TaskCreate.model_validate({"title": "a\x00b"})
    error = exc.value.errors()[0]
    assert error["loc"] == ("title",)
    assert error["type"] == "value_error"


def test_missing_title() -> None:
    with pytest.raises(ValidationError) as exc:
        TaskCreate.model_validate({})
    assert exc.value.errors()[0]["loc"] == ("title",)


@pytest.mark.parametrize(
    "value",
    ["15.01.2027", "2027-02-30", "tomorrow", 20270115, "2027-01-15T00:00:00"],
)
def test_bad_due_date(value: Any) -> None:
    with pytest.raises(ValidationError) as exc:
        TaskCreate.model_validate({"title": "x", "due_date": value})
    assert exc.value.errors()[0]["loc"] == ("due_date",)


def test_task_out_serialises_date() -> None:
    out = TaskOut.from_task(Task(id=1, title="x", due_date=date(2027, 1, 15)))
    assert out.model_dump(mode="json") == {"id": 1, "title": "x", "due_date": "2027-01-15"}
    undated = TaskOut.from_task(Task(id=2, title="y", due_date=None))
    assert undated.model_dump(mode="json")["due_date"] is None
