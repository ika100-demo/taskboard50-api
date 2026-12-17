"""Smoke tests for spec 001 (AC-001.1, AC-001.5): base URL only."""

from __future__ import annotations

import json
import urllib.request
import uuid
from typing import Any

import pytest


def _call(base: str, method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        base + path, data=data, method=method, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.status, json.load(response)


@pytest.mark.smoke
@pytest.mark.writes
def test_smoke_create_task(smoke_base_url: str) -> None:  # AC-001.1
    title = f"smoke-{uuid.uuid4()}"
    status, body = _call(
        smoke_base_url, "POST", "/tasks", {"title": title, "due_date": "2027-01-15"}
    )
    assert status == 201
    assert isinstance(body["id"], int)
    assert body["title"] == title
    assert body["due_date"] == "2027-01-15"


@pytest.mark.smoke
@pytest.mark.writes
def test_smoke_list_in_order(smoke_base_url: str) -> None:  # AC-001.5
    titles = [f"smoke-{uuid.uuid4()}" for _ in range(3)]
    created = [_call(smoke_base_url, "POST", "/tasks", {"title": t})[1] for t in titles]
    status, listed = _call(smoke_base_url, "GET", "/tasks")
    assert status == 200
    remaining = iter(listed)
    # created tasks appear in creation order (subsequence of the full list)
    assert all(any(task == item for item in remaining) for task in created)


@pytest.mark.smoke
def test_smoke_list_tasks_read_only(smoke_base_url: str) -> None:  # AC-001.5
    status, listed = _call(smoke_base_url, "GET", "/tasks")
    assert status == 200
    assert isinstance(listed, list)
