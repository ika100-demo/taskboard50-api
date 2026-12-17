---
spec_id: 001-create-and-list-in-memory-tasks
shape: service-python
spec_hash: 8b652a876d18
summary: In-memory task store with POST /tasks and GET /tasks, bounded at 10,000 tasks
tasks:
  - id: t1
    title: Add in-memory TaskStore and request/response schemas
    files: [src/taskboard50_api/tasks/__init__.py, src/taskboard50_api/tasks/store.py, src/taskboard50_api/tasks/schemas.py, tests/test_task_store.py, tests/test_task_schemas.py]
    covers: [AC-001.1, AC-001.2, AC-001.3, AC-001.4, AC-001.5, AC-001.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Expose POST /tasks and GET /tasks and wire the store into the app
    files: [src/taskboard50_api/tasks/api.py, src/taskboard50_api/tasks/__init__.py, src/taskboard50_api/main.py, tests/conftest.py]
    covers: [AC-001.1, AC-001.2, AC-001.3, AC-001.4, AC-001.5, AC-001.6, AC-001.7, AC-001.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
---

# Plan — 001 Create and list in-memory tasks

Design and contract: [design.md](design.md).

## t1 — Add in-memory TaskStore and request/response schemas

**Files:** src/taskboard50_api/tasks/__init__.py, src/taskboard50_api/tasks/store.py, src/taskboard50_api/tasks/schemas.py, tests/test_task_store.py, tests/test_task_schemas.py
**Covers:** AC-001.1, AC-001.2, AC-001.3, AC-001.4, AC-001.5, AC-001.8
**Goal:** the domain half of the feature: a thread-safe, bounded, in-memory store and the Pydantic models that enforce the input rules, both unit-tested without HTTP.

**Implementation notes:**
- `store.py`: `MAX_TASKS = 10_000`, frozen dataclass `Task(id, title, due_date)`, `TaskLimitReachedError`, `TaskStore(max_tasks=MAX_TASKS)` with `create`, `list`, `__len__` exactly as in design.md; one `threading.Lock` around the limit check, id assignment and append; ids start at 1.
- `store.py`: module-level process store and `get_task_store() -> TaskStore` returning it.
- `schemas.py`: `TaskCreate` with `title: StrictStr` (`Field(min_length=1, max_length=200)`, `after` validator rejecting whitespace-only, value kept as sent) and `due_date: date | None = None` with a `mode="before"` validator accepting only `None` or a string matching `^\d{4}-\d{2}-\d{2}$` that `date.fromisoformat` parses; extra fields ignored (Pydantic default).
- `schemas.py`: `TaskOut(id: int, title: str, due_date: date | None)` with `from_task(task: Task)`; serialises `due_date` as `YYYY-MM-DD` or `null`.
- `__init__.py`: package docstring, re-export `Task`, `TaskStore`, `TaskLimitReachedError`, `MAX_TASKS`, `get_task_store`.
- Unit tests: sequential ids, creation order, list returns a copy, limit raises and leaves the count unchanged (use a small `max_tasks`); schema accepts/rejects the AC-001.3/AC-001.4 examples (`123`, `""`, `"   "`, 201 chars, `"15.01.2027"`, `"2027-02-30"`, `"tomorrow"`, `20270115`, `"2027-01-15T00:00:00"`).
- No HTTP here; `mypy --strict` clean.

**Done when:** `devbox run test-fast` passes for `tests/test_task_store.py` and `tests/test_task_schemas.py`, and `devbox run quality` passes. The acceptance tests pass only after t2.

## t2 — Expose POST /tasks and GET /tasks and wire the store into the app

**Files:** src/taskboard50_api/tasks/api.py, src/taskboard50_api/tasks/__init__.py, src/taskboard50_api/main.py, tests/conftest.py
**Covers:** AC-001.1, AC-001.2, AC-001.3, AC-001.4, AC-001.5, AC-001.6, AC-001.7, AC-001.8
**Goal:** the HTTP contract of design.md on top of t1's store and schemas, plus the per-test store fixture the acceptance tests rely on.

**Implementation notes:**
- `api.py`: `router = APIRouter(tags=["tasks"])`; `POST /tasks` (`status_code=201`, `response_model=TaskOut`) takes `TaskCreate` and `store: TaskStore = Depends(get_task_store)`; on `TaskLimitReachedError` raise `HTTPException(409, "Task limit of 10,000 reached")`.
- `api.py`: `GET /tasks` (`response_model=list[TaskOut]`) returns the store's tasks in creation order.
- Log `task_created` with `task_id` via structlog; never log the title.
- `__init__.py`: also re-export `router`.
- `main.py`: `app.include_router(tasks.router)` after the middleware setup; health, ready, ping and metrics unchanged.
- `tests/conftest.py`: autouse fixture `task_store` from design.md (fresh `TaskStore` per test via `app.dependency_overrides`, removed afterwards); keep the existing `client` fixture.
- 422 stays FastAPI's native body; no custom exception handler.

**Done when:** the acceptance tests for AC-001.1 to AC-001.8 pass and `devbox run ci` is green.
