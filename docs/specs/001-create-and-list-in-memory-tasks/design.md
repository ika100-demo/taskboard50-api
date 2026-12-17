# Design — 001 Create and list in-memory tasks

## Decisions

- Tasks live in a process-local `TaskStore` (a list guarded by a `threading.Lock`), because FastAPI runs sync endpoints in a thread pool and id assignment plus the limit check must be atomic (AC-001.1, AC-001.8). No ADR: the store is a throw-away for this slice (A8); a storage choice in a later spec gets its own ADR.
- The store reaches the endpoints through a FastAPI dependency `get_task_store()`, so tests swap in a fresh store per test (and simulate a restart, AC-001.7) with `app.dependency_overrides` instead of reaching into module globals.
- Validation stays in the Pydantic request model, so invalid input answers with FastAPI's native `422` (A4); no custom error handler.
- `due_date` is checked by a `mode="before"` validator that accepts only a string matching `^\d{4}-\d{2}-\d{2}$` and then `date.fromisoformat`, because Pydantic's lax `date` parsing also accepts integers (Unix timestamps) and date-time strings, which AC-001.4 must reject.
- `title` is `StrictStr` (no coercion from numbers, AC-001.3) with `min_length=1`, `max_length=200`, and an `after` validator rejecting `title.strip() == ""`; the stored value is the value as sent (A3).
- The limit `MAX_TASKS = 10_000` is a constant, not an environment variable: the spec fixes the number (A7) and no environment needs another.
- Endpoints live in an `APIRouter` in a `tasks` package, included by `main.py`, so `main.py` keeps only app wiring.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `src/taskboard50_api/tasks/__init__.py` | package; re-exports `router`, `TaskStore`, `get_task_store` | new |
| `src/taskboard50_api/tasks/store.py` | `Task` record, `TaskStore`, `TaskLimitReachedError`, `MAX_TASKS`, `get_task_store` | new |
| `src/taskboard50_api/tasks/schemas.py` | `TaskCreate` (request), `TaskOut` (response) | new |
| `src/taskboard50_api/tasks/api.py` | `router` with `POST /tasks`, `GET /tasks` | new |
| `src/taskboard50_api/main.py` | `app.include_router(tasks.router)` | changed |
| `tests/conftest.py` | autouse fixture `task_store` giving each test a fresh store | changed |

### Store interface

```python
MAX_TASKS: Final = 10_000

@dataclass(frozen=True)
class Task:
    id: int
    title: str
    due_date: date | None

class TaskLimitReachedError(Exception): ...

class TaskStore:
    def __init__(self, max_tasks: int = MAX_TASKS) -> None: ...
    def create(self, title: str, due_date: date | None) -> Task:   # raises TaskLimitReachedError when full; ids 1, 2, 3 ... (A1)
    def list(self) -> list[Task]:                                   # copy, creation order (A5)
    def __len__(self) -> int: ...

def get_task_store() -> TaskStore:   # returns the module-level process store
```

### Test hook (for the testers)

`tests/conftest.py` gets an autouse fixture:

```python
@pytest.fixture(autouse=True)
def task_store() -> Iterator[TaskStore]:
    store = TaskStore()
    app.dependency_overrides[get_task_store] = lambda: store
    yield store
    app.dependency_overrides.pop(get_task_store, None)
```

- AC-001.7 (restart): create tasks via the API, then `app.dependency_overrides[get_task_store] = lambda: TaskStore()` (a new process store) and `GET /tasks` returns `[]`.
- AC-001.8: seed with `task_store.create(f"t{i}", None)` 10,000 times, then `POST /tasks`.

## Contract

`POST /tasks`, body `application/json`:

| Field | Type | Rule |
|---|---|---|
| `title` | string, required | 1–200 characters, not only whitespace, stored as sent |
| `due_date` | string `YYYY-MM-DD` or `null`, optional | a real calendar date; past dates accepted; missing = `null` |

Unknown fields are ignored (A6).

- `201` → `{"id": int, "title": str, "due_date": "YYYY-MM-DD" | null}` (AC-001.1, AC-001.2). `id` starts at 1 and increases by 1 per created task in the running process.
- `422` → FastAPI's native validation body `{"detail": [{"type": str, "loc": ["body", "<field>"], "msg": str, "input": ...}, ...]}`; an entry's `loc[-1]` is `"title"` (AC-001.3) or `"due_date"` (AC-001.4). A body that is not a JSON object also answers `422` (`loc: ["body"]`). No task is created.
- `409` → `{"detail": "Task limit of 10,000 reached"}` (AC-001.8). No task is created.

`GET /tasks`:

- `200` → JSON array of `{"id", "title", "due_date"}` objects in creation order, oldest first; `[]` when empty (AC-001.5, AC-001.6, AC-001.7). No query parameters.

No authentication on either endpoint (non-goal). Each successful create logs `task_created` with `task_id` (structlog JSON); titles are not logged.

### Smoke

AC-001.1 and AC-001.5 are smoke criteria. Smoke tests that create tasks are `@pytest.mark.smoke` + `@pytest.mark.writes` and use unique titles `smoke-<uuid>`; the list check asserts the created tasks appear in order as a subsequence of `GET /tasks` (other data may exist). A read-only smoke test asserts `GET /tasks` answers `200` with a JSON array, so staging and prod check the endpoint too.

## Data

In memory only: one list of `Task` per process and a counter for the next id; lost on restart and not shared between replicas (A8). Bounded at 10,000 tasks (A7).
