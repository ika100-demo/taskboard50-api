"""Acceptance tests for spec 002: tasks persisted in Postgres (AC-002.2 to AC-002.5)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from scripts.outage_proxy import OutageProxy
from taskboard50_api.main import app

UNAVAILABLE = {"detail": "Tasks are temporarily unavailable. Try again later."}


def _tables(url: str) -> list[str]:
    import psycopg  # noqa: PLC0415

    with psycopg.connect(url) as conn:
        rows = conn.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
        ).fetchall()
    return [r[0] for r in rows]


def test_empty_database_gets_its_tables(  # AC-002.2
    client: TestClient, make_store: Callable[..., Any], empty_database_url: str
) -> None:
    from taskboard50_api.tasks.store import get_task_store  # noqa: PLC0415

    assert "tasks" not in _tables(empty_database_url)
    store = make_store(empty_database_url)
    app.dependency_overrides[get_task_store] = lambda: store
    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready"}
    listed = client.get("/tasks")
    assert listed.status_code == 200
    assert listed.json() == []
    assert "tasks" in _tables(empty_database_url)


def test_two_processes_share_tasks_and_ids(  # AC-002.3
    client: TestClient, task_store: Any, make_store: Callable[..., Any], postgres_url: str
) -> None:
    from taskboard50_api.tasks.store import get_task_store  # noqa: PLC0415

    stores = [task_store, make_store(postgres_url)]
    created = []
    for i in range(6):
        app.dependency_overrides[get_task_store] = lambda s=stores[i % 2]: s
        response = client.post("/tasks", json={"title": f"t{i}"})
        assert response.status_code == 201
        created.append(response.json())
        for reader in stores:
            app.dependency_overrides[get_task_store] = lambda s=reader: s
            assert client.get("/tasks").json() == created
    assert [t["id"] for t in created] == [1, 2, 3, 4, 5, 6]


@pytest.mark.usefixtures("tasks_table")
@pytest.mark.parametrize("creator", [0, 1])
def test_next_id_is_highest_existing_id_plus_one(  # AC-002.3
    client: TestClient,
    task_store: Any,
    make_store: Callable[..., Any],
    postgres_url: str,
    creator: int,
) -> None:
    import psycopg  # noqa: PLC0415

    from taskboard50_api.tasks.store import get_task_store  # noqa: PLC0415

    with psycopg.connect(postgres_url, autocommit=True) as conn:
        conn.execute("INSERT INTO tasks (id, title) VALUES (1, 'a'), (5, 'b')")
    stores = [task_store, make_store(postgres_url)]
    app.dependency_overrides[get_task_store] = lambda: stores[creator]
    response = client.post("/tasks", json={"title": "c"})
    assert response.status_code == 201
    assert response.json()["id"] == 6  # not count + 1 (3)
    app.dependency_overrides[get_task_store] = lambda: stores[1 - creator]
    response = client.post("/tasks", json={"title": "d"})
    assert response.json()["id"] == 7
    assert [t["id"] for t in client.get("/tasks").json()] == [1, 5, 6, 7]


@pytest.mark.usefixtures("tasks_table")
def test_concurrent_creates_through_two_processes_keep_ids_unique(  # AC-002.3
    task_store: Any, make_store: Callable[..., Any], postgres_url: str
) -> None:
    stores = [task_store, make_store(postgres_url)]
    ids: list[int] = []
    errors: list[BaseException] = []

    def create(store: Any) -> None:
        try:
            for i in range(10):
                ids.append(store.create(f"t{i}", None).id)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=create, args=(s,)) for s in stores]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert sorted(ids) == list(range(1, 21))
    assert [t.id for t in task_store.list()] == list(range(1, 21))


@pytest.fixture()
def proxy(postgres_url: str, tasks_table: None) -> Iterator[OutageProxy]:
    """A proxy in front of the test database that the test can cut."""
    with OutageProxy.for_url(postgres_url) as outage_proxy:
        yield outage_proxy


def _attach(proxy: OutageProxy, make_store: Callable[..., Any]) -> OutageProxy:
    """Make the app talk to Postgres through the proxy (in the test body, so a missing store
    class is a failed assertion, not a setup error)."""
    from taskboard50_api.tasks.store import get_task_store  # noqa: PLC0415

    store = make_store(proxy.url)
    app.dependency_overrides[get_task_store] = lambda: store
    return proxy


def test_database_down_answers_503_and_creates_nothing(  # AC-002.4
    client: TestClient, proxy: OutageProxy, make_store: Callable[..., Any], task_store: Any
) -> None:
    outage = _attach(proxy, make_store)
    assert client.post("/tasks", json={"title": "before"}).status_code == 201
    outage.cut()
    for send in (
        lambda: client.post("/tasks", json={"title": "during"}),
        lambda: client.get("/tasks"),
    ):
        started = time.monotonic()
        response = send()
        assert time.monotonic() - started < 5
        assert response.status_code == 503
        assert response.json() == UNAVAILABLE
    outage.restore()
    assert task_store.count() == 1


def test_database_down_at_the_first_request_answers_503(  # AC-002.4
    client: TestClient, proxy: OutageProxy, make_store: Callable[..., Any]
) -> None:
    outage = _attach(proxy, make_store)
    outage.cut()
    started = time.monotonic()
    response = client.get("/tasks")
    assert time.monotonic() - started < 5
    assert response.status_code == 503
    assert response.json() == UNAVAILABLE


def test_ready_follows_the_database_and_health_stays_ok(  # AC-002.5
    client: TestClient, proxy: OutageProxy, make_store: Callable[..., Any]
) -> None:
    outage = _attach(proxy, make_store)
    assert client.get("/ready").status_code == 200
    outage.cut()
    assert client.get("/ready").status_code == 503
    assert client.get("/health").status_code == 200
    assert client.get("/health").json() == {"status": "ok"}
    outage.restore()
    deadline = time.monotonic() + 15
    status = 503
    while time.monotonic() < deadline:
        status = client.get("/ready").status_code
        if status == 200:
            break
        time.sleep(0.5)
    assert status == 200
    assert client.get("/health").status_code == 200
