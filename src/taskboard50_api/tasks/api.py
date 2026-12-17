"""HTTP routes for tasks."""

from __future__ import annotations

import structlog
from fastapi import APIRouter, Depends, HTTPException

from taskboard50_api.tasks.schemas import TaskCreate, TaskOut
from taskboard50_api.tasks.store import (
    TaskLimitReachedError,
    TaskStore,
    TaskStoreUnavailableError,
    get_task_store,
)

router = APIRouter(tags=["tasks"])
log = structlog.get_logger()

UNAVAILABLE_DETAIL = "Tasks are temporarily unavailable. Try again later."


def _unavailable(err: TaskStoreUnavailableError) -> HTTPException:
    log.warning("tasks_unavailable", error=type(err).__name__)
    return HTTPException(status_code=503, detail=UNAVAILABLE_DETAIL)


@router.post("/tasks", status_code=201, response_model=TaskOut)
def create_task(
    body: TaskCreate,
    store: TaskStore = Depends(get_task_store),  # noqa: B008
) -> TaskOut:
    """Create a task."""
    try:
        task = store.create(body.title, body.due_date)
    except TaskLimitReachedError:
        raise HTTPException(status_code=409, detail="Task limit of 10,000 reached") from None
    except TaskStoreUnavailableError as err:
        raise _unavailable(err) from None
    log.info("task_created", task_id=task.id)
    return TaskOut.from_task(task)


@router.get("/tasks", response_model=list[TaskOut])
def list_tasks(
    store: TaskStore = Depends(get_task_store),  # noqa: B008
) -> list[TaskOut]:
    """List all tasks, oldest first."""
    try:
        tasks = store.list()
    except TaskStoreUnavailableError as err:
        raise _unavailable(err) from None
    return [TaskOut.from_task(t) for t in tasks]
