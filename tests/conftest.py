"""Shared pytest fixtures: a real Postgres for the task store (design.md, "Test hook")."""

from __future__ import annotations

import contextlib
import os
import shutil
import socket
import subprocess
import tempfile
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import pytest
from fastapi.testclient import TestClient

from taskboard50_api.main import app


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    """URL of a test database: TEST_DATABASE_URL, else a throwaway local cluster (trust auth)."""
    external = os.environ.get("TEST_DATABASE_URL")
    if external:
        yield external
        return
    root = Path(tempfile.mkdtemp(prefix="pgtest-"))
    data = root / "data"
    port = _free_port()
    subprocess.run(
        ["initdb", "-D", str(data), "-U", "postgres", "-A", "trust", "-E", "UTF8", "--no-locale"],
        check=True,
        capture_output=True,
    )
    options = f"-c listen_addresses=127.0.0.1 -p {port} -c unix_socket_directories= -c fsync=off"
    subprocess.run(
        ["pg_ctl", "-D", str(data), "-o", options, "-l", str(root / "log"), "-w", "start"],
        check=True,
        capture_output=True,
    )
    try:
        yield f"postgresql://postgres@127.0.0.1:{port}/postgres"
    finally:
        subprocess.run(
            ["pg_ctl", "-D", str(data), "-m", "immediate", "-w", "stop"],
            check=False,
            capture_output=True,
        )
        shutil.rmtree(root, ignore_errors=True)


@pytest.fixture()
def empty_database_url(postgres_url: str) -> Iterator[str]:
    """A new empty database on the test server, dropped afterwards."""
    import psycopg  # noqa: PLC0415

    name = f"test_{uuid.uuid4().hex}"
    with psycopg.connect(postgres_url, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    try:
        yield urlunsplit(urlsplit(postgres_url)._replace(path=f"/{name}"))
    finally:
        with psycopg.connect(postgres_url, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture()
def make_store() -> Iterator[Callable[..., Any]]:
    """Factory for one 'service process' (a TaskStore); all closed at teardown."""
    from taskboard50_api.tasks.store import MAX_TASKS, TaskStore  # noqa: PLC0415

    stores: list[Any] = []

    def factory(url: str, *, max_tasks: int = MAX_TASKS) -> Any:
        try:
            store = TaskStore(url, max_tasks=max_tasks)
        except TypeError as exc:
            msg = f"TaskStore must accept a conninfo and max_tasks: {exc}"
            raise AssertionError(msg) from exc
        stores.append(store)
        return store

    yield factory
    for store in stores:
        with contextlib.suppress(Exception):
            store.close()


@pytest.fixture(autouse=True)
def task_store(request: pytest.FixtureRequest) -> Iterator[Any]:
    """A fresh Postgres task store per test, injected through the dependency override."""
    if request.node.get_closest_marker("smoke"):
        yield None
        return
    import psycopg  # noqa: PLC0415

    from taskboard50_api.tasks.store import TaskStore, get_task_store  # noqa: PLC0415

    url = request.getfixturevalue("postgres_url")
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS tasks")
    store = TaskStore(url)
    app.dependency_overrides[get_task_store] = lambda: store
    yield store
    app.dependency_overrides.pop(get_task_store, None)
    with contextlib.suppress(Exception):
        store.close()


@pytest.fixture()
def tasks_table(postgres_url: str, task_store: Any) -> None:
    """Create the `tasks` table (design.md, Data) so a test can seed or cut before any request."""
    import psycopg  # noqa: PLC0415

    with psycopg.connect(postgres_url, autocommit=True) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS tasks ("
            " id integer PRIMARY KEY CHECK (id >= 1),"
            " title text NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),"
            " due_date date)"
        )


@pytest.fixture()
def client() -> TestClient:
    """A TestClient for the FastAPI application."""
    return TestClient(app)
