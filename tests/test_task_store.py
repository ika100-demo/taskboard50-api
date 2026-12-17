"""Unit tests for the Postgres task store."""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import date
from typing import Any

import pytest

from taskboard50_api.tasks.store import MAX_TASKS, TaskLimitReachedError


def test_ids_are_sequential_from_one(
    empty_database_url: str, make_store: Callable[..., Any]
) -> None:
    store = make_store(empty_database_url)
    assert [store.create(f"t{i}", None).id for i in range(3)] == [1, 2, 3]


def test_list_in_creation_order(empty_database_url: str, make_store: Callable[..., Any]) -> None:
    store = make_store(empty_database_url)
    store.create("b", None)
    store.create("a", date(2027, 1, 15))
    tasks = store.list()
    assert [t.title for t in tasks] == ["b", "a"]
    assert tasks[1].due_date == date(2027, 1, 15)


def test_tasks_persist_across_stores(
    empty_database_url: str, make_store: Callable[..., Any]
) -> None:
    make_store(empty_database_url).create("a", None)
    other = make_store(empty_database_url)
    assert [t.title for t in other.list()] == ["a"]
    assert other.create("b", None).id == 2


def test_limit_raises_and_leaves_count_unchanged(
    empty_database_url: str, make_store: Callable[..., Any]
) -> None:
    store = make_store(empty_database_url, max_tasks=2)
    store.create("a", None)
    store.create("b", None)
    with pytest.raises(TaskLimitReachedError):
        store.create("c", None)
    assert store.count() == 2


def test_default_limit() -> None:
    assert MAX_TASKS == 10_000


def test_concurrent_creates_from_two_stores(
    empty_database_url: str, make_store: Callable[..., Any]
) -> None:
    stores = [make_store(empty_database_url), make_store(empty_database_url)]
    stores[0].ensure_schema()
    ids: list[int] = []

    def work(store: Any) -> None:
        ids.extend(store.create("x", None).id for _ in range(10))

    threads = [threading.Thread(target=work, args=(s,)) for s in stores]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(ids) == list(range(1, 21))
    assert [t.id for t in stores[1].list()] == list(range(1, 21))


def test_schema_is_idempotent_when_ensured_at_once(
    empty_database_url: str, make_store: Callable[..., Any]
) -> None:
    stores = [make_store(empty_database_url) for _ in range(2)]
    errors: list[Exception] = []

    def work(store: Any) -> None:
        try:
            store.ensure_schema()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(s,)) for s in stores]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    stores[0].ensure_schema()
    assert stores[0].count() == 0
