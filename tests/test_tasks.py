"""Acceptance tests for spec 001: create and list in-memory tasks."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from taskboard50_api.main import app


def _locs(response: Any) -> list[Any]:
    return [err["loc"][-1] for err in response.json()["detail"]]


def test_create_task_with_due_date(client: TestClient) -> None:  # AC-001.1
    response = client.post("/tasks", json={"title": "Buy milk", "due_date": "2027-01-15"})
    assert response.status_code == 201
    body = response.json()
    assert isinstance(body["id"], int)
    assert not isinstance(body["id"], bool)
    assert body["title"] == "Buy milk"
    assert body["due_date"] == "2027-01-15"


def test_ids_are_unique(client: TestClient) -> None:  # AC-001.1
    responses = [client.post("/tasks", json={"title": f"t{i}"}) for i in range(5)]
    assert [r.status_code for r in responses] == [201] * 5
    ids = [r.json()["id"] for r in responses]
    assert len(set(ids)) == 5


def test_create_task_without_due_date(client: TestClient) -> None:  # AC-001.2
    response = client.post("/tasks", json={"title": "Call Anna"})
    assert response.status_code == 201
    body = response.json()
    assert body["title"] == "Call Anna"
    assert body["due_date"] is None


def test_create_task_with_null_due_date(client: TestClient) -> None:  # AC-001.2
    response = client.post("/tasks", json={"title": "Call Anna", "due_date": None})
    assert response.status_code == 201
    assert response.json()["due_date"] is None


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"due_date": "2027-01-15"},
        {"title": 123},
        {"title": None},
        {"title": ["a"]},
        {"title": ""},
        {"title": "   "},
        {"title": "x" * 201},
    ],
)
def test_invalid_title_rejected(client: TestClient, payload: dict[str, Any]) -> None:  # AC-001.3
    response = client.post("/tasks", json=payload)
    assert response.status_code == 422
    assert "title" in _locs(response)
    assert client.get("/tasks").json() == []


def test_title_of_200_chars_accepted(client: TestClient) -> None:  # AC-001.3
    response = client.post("/tasks", json={"title": "x" * 200})
    assert response.status_code == 201


@pytest.mark.parametrize(
    "due",
    [
        "15.01.2027",
        "2027-02-30",
        "tomorrow",
        "",
        20270115,
        "2027-01-15T10:00:00",
        "2027-01-15T10:00:00Z",
    ],
)
def test_invalid_due_date_rejected(client: TestClient, due: Any) -> None:  # AC-001.4
    response = client.post("/tasks", json={"title": "Valid", "due_date": due})
    assert response.status_code == 422
    assert "due_date" in _locs(response)
    assert client.get("/tasks").json() == []


def test_list_in_creation_order(client: TestClient) -> None:  # AC-001.5
    payloads = [
        {"title": "A", "due_date": "2027-03-01"},
        {"title": "B"},
        {"title": "C", "due_date": "2026-12-31"},
    ]
    created = [client.post("/tasks", json=p).json() for p in payloads]
    response = client.get("/tasks")
    assert response.status_code == 200
    assert response.json() == created
    assert [t["title"] for t in response.json()] == ["A", "B", "C"]


def test_list_empty(client: TestClient) -> None:  # AC-001.6
    response = client.get("/tasks")
    assert response.status_code == 200
    assert response.json() == []


def test_tasks_survive_a_restart(  # AC-002.1
    client: TestClient, task_store: Any, make_store: Callable[..., Any], postgres_url: str
) -> None:
    from taskboard50_api.tasks.store import get_task_store  # noqa: PLC0415

    payloads = [
        {"title": "A", "due_date": "2027-03-01"},
        {"title": "B"},
        {"title": "C", "due_date": "2026-12-31"},
    ]
    created = [client.post("/tasks", json=p).json() for p in payloads]
    before = client.get("/tasks").json()
    assert before == created
    task_store.close()  # the service stops
    restarted = make_store(postgres_url)  # and starts again against the same database
    app.dependency_overrides[get_task_store] = lambda: restarted
    response = client.get("/tasks")
    assert response.status_code == 200
    assert response.json() == before
    assert [t["id"] for t in response.json()] == sorted(t["id"] for t in created)
    assert [t["title"] for t in response.json()] == ["A", "B", "C"]
    assert [t["due_date"] for t in response.json()] == ["2027-03-01", None, "2026-12-31"]


def _seed_tasks(url: str, count: int) -> None:
    import psycopg  # noqa: PLC0415

    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO tasks SELECT g, 't' || g, NULL FROM generate_series(1, %s) g", (count,)
        )


@pytest.mark.usefixtures("tasks_table")
def test_limit_reached_returns_409_through_either_process(  # AC-002.6
    client: TestClient, task_store: Any, make_store: Callable[..., Any], postgres_url: str
) -> None:
    from taskboard50_api.tasks.store import get_task_store  # noqa: PLC0415

    _seed_tasks(postgres_url, 10_000)
    other = make_store(postgres_url)
    for store in (task_store, other):
        app.dependency_overrides[get_task_store] = lambda store=store: store
        response = client.post("/tasks", json={"title": "one too many"})
        assert response.status_code == 409
        assert response.json() == {"detail": "Task limit of 10,000 reached"}
        listed = client.get("/tasks")
        assert listed.status_code == 200
        assert len(listed.json()) == 10_000


@pytest.mark.usefixtures("tasks_table")
def test_limit_counted_across_processes_when_created_concurrently(  # AC-002.6
    task_store: Any, make_store: Callable[..., Any], postgres_url: str
) -> None:
    from taskboard50_api.tasks.store import TaskLimitReachedError  # noqa: PLC0415

    _seed_tasks(postgres_url, 9_999)
    stores = [task_store, make_store(postgres_url)]
    outcomes: list[str] = []
    barrier = threading.Barrier(2)

    def create(store: Any) -> None:
        barrier.wait()
        try:
            store.create("last", None)
            outcomes.append("created")
        except TaskLimitReachedError:
            outcomes.append("limit")

    threads = [threading.Thread(target=create, args=(s,)) for s in stores]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(outcomes) == ["created", "limit"]
    assert task_store.count() == 10_000
