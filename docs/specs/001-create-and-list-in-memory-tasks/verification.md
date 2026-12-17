# Verification — 001 Create and list in-memory tasks

**Result:** pass
**Commit:** da965ff · **Base:** ad2279e · **Trace:** 8/8 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-001.1 | met | `tests/test_tasks.py::test_create_task_with_due_date`, `::test_ids_are_unique`, `tests/test_smoke_tasks.py::test_smoke_create_task` | `src/taskboard50_api/tasks/api.py:15`, `src/taskboard50_api/tasks/store.py:34` | asserts 201, integer (non-bool) id, exact title and `"2027-01-15"`; five creates give five distinct ids |
| AC-001.2 | met | `tests/test_tasks.py::test_create_task_without_due_date`, `::test_create_task_with_null_due_date` | `src/taskboard50_api/tasks/schemas.py:20`, `src/taskboard50_api/tasks/schemas.py:33` | both forms: 201 and `due_date` is `null` |
| AC-001.3 | met | `tests/test_tasks.py::test_invalid_title_rejected` (missing, 123, null, list, `""`, `"   "`, 201 chars), `::test_title_of_200_chars_accepted` | `src/taskboard50_api/tasks/schemas.py:19`, `src/taskboard50_api/tasks/schemas.py:22` | asserts 422, `title` in `loc`, and `GET /tasks == []` (no task created); 200-char boundary accepted |
| AC-001.4 | met | `tests/test_tasks.py::test_invalid_due_date_rejected` (`"15.01.2027"`, `"2027-02-30"`, `"tomorrow"`, `""`, `20270115`, date-time strings) | `src/taskboard50_api/tasks/schemas.py:30` | asserts 422, `due_date` in `loc`, no task created; regex plus `date.fromisoformat` rejects lax Pydantic inputs |
| AC-001.5 | met | `tests/test_tasks.py::test_list_in_creation_order`, `tests/test_smoke_tasks.py::test_smoke_list_in_order`, `::test_smoke_list_tasks_read_only` | `src/taskboard50_api/tasks/api.py:29`, `src/taskboard50_api/tasks/store.py:43` | asserts 200 and the list equals exactly the three creation responses in order |
| AC-001.6 | met | `tests/test_tasks.py::test_list_empty` | `src/taskboard50_api/tasks/api.py:29`, `src/taskboard50_api/tasks/store.py:52` | 200 and `[]` |
| AC-001.7 | met | `tests/test_tasks.py::test_restart_loses_tasks` | `src/taskboard50_api/tasks/store.py:52` (process-local store, no persistence) | restart simulated by swapping in a new `TaskStore` via `dependency_overrides`, as design.md specifies; the store is a plain module-level object, so a real restart loses it too |
| AC-001.8 | met | `tests/test_tasks.py::test_limit_reached_returns_409` | `src/taskboard50_api/tasks/store.py:37`, `src/taskboard50_api/tasks/api.py:23` | seeds 10,000, asserts 409 with `{"detail": "Task limit of 10,000 reached"}` and `GET /tasks` length 10,000; limit check and append under one lock |

## Non-goals

No persistence, single-task read/update/delete, filtering/pagination, authentication, ownership or extra fields were added. `src/taskboard50_api/main.py:26` only adds `include_router`; health, ready, ping and metrics are unchanged. No template-owned layout touched. ✔

## Deviations from the plan

- `tests/test_tasks.py` and `tests/test_smoke_tasks.py` are in no task's `files`: they are the acceptance tests written before the build (commit d5acebb, unchanged since). Acceptable.
- `tests/conftest.py` fixture `task_store` wraps the import in `try/except ImportError` (so the red-test phase could collect) and is typed `Iterator[Any]` rather than `Iterator[TaskStore]`; behaviour matches design.md. Acceptable.
- `TaskStore.__len__` (`store.py:48`) reads without the lock; it is not used by the endpoints. Acceptable.
- All plan tasks (t1, t2) are `done: true`.

## Contract

Matches `design.md`: `POST /tasks` 201 / native 422 / 409 `{"detail": "Task limit of 10,000 reached"}`, `GET /tasks` 200 array in creation order, ids from 1, `task_created` logged with `task_id` only (`api.py:25`). No `contract/` copy exists for this service. ✔

## Mutation check (report only)

16 of 20 mutants of the changed code were caught by the acceptance tests (80 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `src/taskboard50_api/tasks/store.py:57 return value → None`
- `src/taskboard50_api/tasks/store.py:49 return value → None`
- `src/taskboard50_api/tasks/store.py:13 True → False`
- `src/taskboard50_api/tasks/store.py:39 1 → 2`
