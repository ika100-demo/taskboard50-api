---
spec_id: 002-persist-tasks-in-postgres
shape: service-python
spec_hash: 7dd686ecc8a3
summary: Postgres-backed TaskStore (psycopg 3 pool, self-created schema, locked id and limit), 503 on outage, database readiness
tasks:
  - id: t1
    title: Add psycopg, psycopg-pool and the devbox Postgres
    files: [pyproject.toml, uv.lock, devbox.json, devbox.lock]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: Document the database variables and retire the in-memory notes of spec 001
    files: [docs/env-vars.md, docs/project-notes.md, docs/specs/001-create-and-list-in-memory-tasks/spec.md]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Replace the in-memory TaskStore with the Postgres store and its test harness
    files: [src/taskboard50_api/tasks/store.py, tests/test_task_store.py, tests/conftest.py]
    covers: [AC-002.1, AC-002.2, AC-002.3, AC-002.6, AC-002.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: Answer 503 on database outage, database readiness and lifespan
    files: [src/taskboard50_api/tasks/api.py, src/taskboard50_api/tasks/__init__.py, src/taskboard50_api/tasks/schemas.py, src/taskboard50_api/main.py, tests/test_task_schemas.py]
    covers: [AC-002.2, AC-002.4, AC-002.5]
    parallel_safe: true
    depends_on: [t2]
    done: true
---

# Plan — 002 Persist tasks in Postgres

Design and contract: [design.md](design.md).

## t1 — Add psycopg, psycopg-pool and the devbox Postgres

**Files:** pyproject.toml, uv.lock, devbox.json, devbox.lock
**Covers:** none (enables every criterion)
**Goal:** the driver and a Postgres server binary for the tests, installed before the acceptance tests that import psycopg.

**Implementation notes:**
- `pyproject.toml` dependencies: `psycopg[binary]>=3.2`, `psycopg-pool>=3.2` (`check=` needs 3.2). Refresh `uv.lock` through devbox (the init hook's `uv sync` relocks; never `uv add` directly).
- `devbox.json` packages: add `postgresql@16` (provides `initdb`/`pg_ctl` for the t2 test harness); let devbox update `devbox.lock`.

**Done when:** `devbox run ci` is green with the unchanged suite, and `initdb --version` resolves inside `devbox shell`.

## t4 — Document the database variables and retire the in-memory notes of spec 001

**Files:** docs/env-vars.md, docs/project-notes.md, docs/specs/001-create-and-list-in-memory-tasks/spec.md
**Covers:** none (documentation the spec's notes ask for)
**Goal:** operators see the new variables; spec 001 no longer claims tasks are in memory.

**Implementation notes:**
- `docs/env-vars.md`: new section "Database": `DATABASE_URL` (no default; libpq URL, example `postgresql://host:5432/<db>`, injected by `uses: postgres`), `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD` (used when `DATABASE_URL` is unset), and `TEST_DATABASE_URL` (tests only). Fixed timeouts: connect 3 s, statement 3 s, readiness 2 s.
- `docs/project-notes.md` (create): deliberate deviation: devbox package `postgresql@16` for the test harness; re-add it after `/platform:update` if an update drops it.
- Spec 001: strike the non-goal "Persistent storage …" and assumption A8 (`~~…~~`, never delete), each with "superseded by spec 002 on 2026-12-17"; one changelog line.

**Done when:** `devbox run spec-check` passes.

## t2 — Replace the in-memory TaskStore with the Postgres store and its test harness

**Files:** src/taskboard50_api/tasks/store.py, tests/test_task_store.py, tests/conftest.py
**Covers:** AC-002.1, AC-002.2, AC-002.3, AC-002.6
**Goal:** the store of design.md "Store interface" (durable, shared by every process, exact ids and limit across processes) and the conftest fixtures of design.md "Test hook" the acceptance tests use.

**Implementation notes:**
- `TaskStore(conninfo, *, max_tasks=MAX_TASKS)` over a `psycopg_pool.ConnectionPool` with the parameters in design.md; `open(wait=False)`; `close()` idempotent.
- `ensure_schema()`: DDL from design.md "Data" in a transaction under `pg_advisory_xact_lock(SCHEMA_LOCK_ID)`; remember success; `create`/`list`/`count`/`check` call it until it succeeded.
- `create`: one transaction, `LOCK TABLE tasks IN EXCLUSIVE MODE`, count and max, limit check, insert `max + 1` with `RETURNING`; `list`: `ORDER BY id`; rows mapped to `Task`. `check()`: `pool.connection(timeout=READY_TIMEOUT_S)`, `SELECT 1`.
- Wrap `psycopg.OperationalError` and `psycopg.InterfaceError` into `TaskStoreUnavailableError` (`from err`); let other errors through.
- `get_task_store()`: lazy, lock-guarded module store from `os.environ.get("DATABASE_URL", "")`; `close_task_store()`. Remove `__len__`.
- `tests/conftest.py` `postgres_url` (session): `TEST_DATABASE_URL` wins; otherwise `initdb`/`pg_ctl` from PATH in a `tmp_path_factory` dir, free port, `127.0.0.1` only, unix sockets disabled, trust auth, `fsync=off`, started only when requested; stop with `-m immediate` in a `finally`. A missing `initdb` fails with a message naming `devbox shell` and `TEST_DATABASE_URL`. No password in any URL (secrets scan).
- `tests/conftest.py`: `empty_database_url`, `make_store`, and the autouse `task_store` switched to the Postgres version (yields `None` for `smoke`-marked tests, `DROP TABLE IF EXISTS tasks` before each test, override removed and store closed afterwards); `client` unchanged.
- `tests/test_task_store.py`: rewrite against `postgres_url`/`make_store`: ids 1..n, order, persistence across two stores, limit with a small `max_tasks`, concurrent creates from two stores, schema idempotent when two stores ensure it at once.

**Done when:** the acceptance tests for AC-002.1, AC-002.3 and AC-002.6 pass, AC-002.2's `GET /tasks` part passes, `tests/test_task_store.py` passes, and `devbox run quality` is green. AC-002.4/AC-002.5 tests pass only after t3.

## t3 — Answer 503 on database outage, database readiness and lifespan

**Files:** src/taskboard50_api/tasks/api.py, src/taskboard50_api/tasks/__init__.py, src/taskboard50_api/tasks/schemas.py, src/taskboard50_api/main.py, tests/test_task_schemas.py
**Covers:** AC-002.2, AC-002.4, AC-002.5
**Goal:** the HTTP side of design.md "App wiring": `503` with the contract's detail, a readiness probe that follows the database, `/health` untouched.

**Implementation notes:**
- `api.py`: `UNAVAILABLE_DETAIL = "Tasks are temporarily unavailable. Try again later."`; both routes catch `TaskStoreUnavailableError` → `HTTPException(503, UNAVAILABLE_DETAIL)`; log `tasks_unavailable` with the exception class only.
- `main.py`: `/ready` takes `store: TaskStore = Depends(get_task_store)`, `store.check()` → `200 {"status": "ready"}`, else `JSONResponse(503, {"status": "not ready"})` and log `ready_check_failed`. `/health`, `/ping`, `/metrics` unchanged.
- `main.py`: lifespan as in design.md (startup `ensure_schema()` through the override-aware lookup, tolerant of an outage; shutdown `close_task_store()`).
- `schemas.py`: `title` containing `"\x00"` → `ValueError` (422, `loc` ends in `title`); `tests/test_task_schemas.py`: one case for it.
- `__init__.py`: re-export `TaskStoreUnavailableError`, `close_task_store`; docstring without "in-memory".

**Done when:** the acceptance tests for AC-002.2, AC-002.4 and AC-002.5 pass, the 001 acceptance tests of active criteria and `tests/test_contract.py` still pass, and `devbox run ci` is green.
