"""Shared pytest fixtures."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from taskboard50_api.main import app


@pytest.fixture(autouse=True)
def task_store() -> Iterator[Any]:
    """A fresh task store per test, injected through the dependency override."""
    try:
        from taskboard50_api.tasks.store import TaskStore, get_task_store  # noqa: PLC0415
    except ImportError:  # the tasks package does not exist yet
        yield None
        return
    store = TaskStore()
    app.dependency_overrides[get_task_store] = lambda: store
    yield store
    app.dependency_overrides.pop(get_task_store, None)


@pytest.fixture()
def client() -> TestClient:
    """A TestClient for the FastAPI application."""
    return TestClient(app)
