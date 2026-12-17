"""Acceptance tests for spec 001: create and list in-memory tasks."""

from __future__ import annotations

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


def test_restart_loses_tasks(client: TestClient) -> None:  # AC-001.7
    from taskboard50_api.tasks.store import TaskStore, get_task_store  # noqa: PLC0415

    assert client.post("/tasks", json={"title": "A"}).status_code == 201
    assert client.post("/tasks", json={"title": "B"}).status_code == 201
    assert len(client.get("/tasks").json()) == 2
    app.dependency_overrides[get_task_store] = lambda: TaskStore()
    response = client.get("/tasks")
    assert response.status_code == 200
    assert response.json() == []


def test_limit_reached_returns_409(client: TestClient) -> None:  # AC-001.8
    from taskboard50_api.tasks.store import get_task_store  # noqa: PLC0415

    task_store = app.dependency_overrides[get_task_store]()
    for i in range(10_000):
        task_store.create(f"t{i}", None)
    response = client.post("/tasks", json={"title": "one too many"})
    assert response.status_code == 409
    assert response.json() == {"detail": "Task limit of 10,000 reached"}
    listed = client.get("/tasks")
    assert listed.status_code == 200
    assert len(listed.json()) == 10_000
