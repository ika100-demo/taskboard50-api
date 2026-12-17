"""Unit tests for the in-memory task store."""

from __future__ import annotations

from datetime import date

import pytest

from taskboard50_api.tasks.store import MAX_TASKS, TaskLimitReachedError, TaskStore, get_task_store


def test_ids_are_sequential_from_one() -> None:
    store = TaskStore()
    assert [store.create(f"t{i}", None).id for i in range(3)] == [1, 2, 3]


def test_list_in_creation_order() -> None:
    store = TaskStore()
    store.create("b", None)
    store.create("a", date(2027, 1, 15))
    assert [t.title for t in store.list()] == ["b", "a"]
    assert store.list()[1].due_date == date(2027, 1, 15)


def test_list_returns_a_copy() -> None:
    store = TaskStore()
    store.create("a", None)
    store.list().clear()
    assert len(store) == 1


def test_limit_raises_and_leaves_count_unchanged() -> None:
    store = TaskStore(max_tasks=2)
    store.create("a", None)
    store.create("b", None)
    with pytest.raises(TaskLimitReachedError):
        store.create("c", None)
    assert len(store) == 2


def test_default_limit_and_process_store() -> None:
    assert MAX_TASKS == 10_000
    assert get_task_store() is get_task_store()
