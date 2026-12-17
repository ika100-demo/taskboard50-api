# Design — 002 Persist tasks in Postgres

## Decisions

- Tasks are stored in Postgres through **psycopg 3** (`psycopg[binary]`, wheels with libpq, so the slim image needs no system package) and a **`psycopg_pool.ConnectionPool`** per process. The endpoints stay sync (FastAPI's thread pool), so the sync driver fits; a pool bounds connections per replica (2 replicas x 10) instead of one connection per request thread. No ORM: one table, three columns. Outlives this feature, so it gets an ADR (`postgres-task-storage`, created with `cplat adr add`).
- The schema is created by the service itself (AC-002.2) with idempotent DDL (`CREATE TABLE IF NOT EXISTS`) inside a transaction holding `pg_advisory_xact_lock(SCHEMA_LOCK_ID)`, so two replicas starting at once do not race on the catalog. No Alembic until a schema change needs a migration. Part of the same ADR.
- `id` is assigned by the service, not a sequence: the contract fixes "highest existing id plus 1" (AC-002.3). Each create runs in one transaction that takes `LOCK TABLE tasks IN EXCLUSIVE MODE` (readers continue, writers of every replica queue), reads `count(*)` and `max(id)`, checks the limit, inserts. That makes ids and the 10,000 limit exact across processes (AC-002.3, AC-002.6). Lock waits fall under the 3 s statement timeout, so a stuck lock answers `503`, never hangs.
- The class keeps its name `TaskStore` and the dependency `get_task_store()` stays the seam, so the 001 routes and tests keep their shape; its constructor now takes the connection string. The module-level store is created lazily on the first `get_task_store()` call (pool opened with `wait=False`), so the app imports and starts while the database is down (AC-002.5) and tests override it before any connection is made.
- Connection settings come only from the environment: conninfo is `DATABASE_URL`, or `""` when it is unset, in which case libpq reads `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD` itself. No default host, user or password in code (spec note).
- Database failure is one exception type, `TaskStoreUnavailableError`, raised by the store for `psycopg.OperationalError` (includes `psycopg_pool.PoolTimeout` and `QueryCanceled` from the statement timeout) and `psycopg.InterfaceError`. The routes map it to `503`; any other psycopg error stays a `500` so bugs are not hidden as outages.
- Readiness checks the database (`TaskStore.check()`, 2 s) and also ensures the schema, so the probe of a fresh deployment creates the table (AC-002.2) and recovers by itself once the database is back (AC-002.5). `/health` never touches the database.
- A title containing the NUL character (`\u0000`) is rejected with `422` (`type: value_error`, `loc: ["body", "title"]`): Postgres `text` cannot store it, and without the check it would be a `500`. This is the 001 whitespace rule's error shape; no other input rule changes (system A2).
- Tests run against a real Postgres: a throwaway cluster started by a session fixture from `initdb`/`pg_ctl` of the devbox package `postgresql@16` (TCP on 127.0.0.1, trust auth, no password), or the server in `TEST_DATABASE_URL` when set. No Docker and no change to the template's `ci.yml`, because CI already installs the devbox packages. The extra devbox package is a deliberate deviation recorded in `docs/project-notes.md`.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `src/taskboard50_api/tasks/store.py` | Postgres `TaskStore` (pool, schema, create, list, count, check, close), `Task`, `MAX_TASKS`, `TaskLimitReachedError`, `TaskStoreUnavailableError`, lazy `get_task_store()`, `close_task_store()` | changed |
| `src/taskboard50_api/tasks/api.py` | maps `TaskStoreUnavailableError` to `503` on both routes | changed |
| `src/taskboard50_api/tasks/schemas.py` | NUL check on `title` | changed |
| `src/taskboard50_api/tasks/__init__.py` | re-exports incl. `TaskStoreUnavailableError`; docstring no longer "in-memory" | changed |
| `src/taskboard50_api/main.py` | `/ready` checks the store; lifespan (startup schema attempt, shutdown close) | changed |
| `tests/conftest.py` | Postgres test harness and per-test store | changed |

### Store interface

```python
MAX_TASKS: Final = 10_000
CONNECT_TIMEOUT_S: Final = 3
STATEMENT_TIMEOUT_MS: Final = 3_000
POOL_TIMEOUT_S: Final = 3.0      # wait for a pooled connection; < 5 s overall (AC-002.4)
READY_TIMEOUT_S: Final = 2.0     # /ready (spec: Timeouts)
SCHEMA_LOCK_ID: Final = <a fixed bigint constant>

@dataclass(frozen=True)
class Task:                      # unchanged
    id: int
    title: str
    due_date: date | None

class TaskLimitReachedError(Exception): ...
class TaskStoreUnavailableError(Exception): ...   # the database cannot be reached / timed out

class TaskStore:
    def __init__(self, conninfo: str, *, max_tasks: int = MAX_TASKS) -> None:
        # ConnectionPool(conninfo, min_size=1, max_size=10, timeout=POOL_TIMEOUT_S, open=False,
        #   check=ConnectionPool.check_connection,
        #   kwargs={"connect_timeout": CONNECT_TIMEOUT_S,
        #           "options": f"-c statement_timeout={STATEMENT_TIMEOUT_MS}",
        #           "tcp_user_timeout": STATEMENT_TIMEOUT_MS,   # a silent network fails too (Linux)
        #           "application_name": "taskboard50-api"});  pool.open(wait=False)
    def ensure_schema(self) -> None:          # idempotent; advisory-locked DDL; remembers success
    def create(self, title: str, due_date: date | None) -> Task:   # TaskLimitReachedError | TaskStoreUnavailableError
    def list(self) -> list[Task]:             # ORDER BY id; TaskStoreUnavailableError
    def count(self) -> int:                   # TaskStoreUnavailableError
    def check(self) -> None:                  # ensure_schema + SELECT 1, pool wait READY_TIMEOUT_S; TaskStoreUnavailableError
    def close(self) -> None:                  # closes the pool; idempotent

def get_task_store() -> TaskStore:   # lazily builds the process store from os.environ.get("DATABASE_URL", ""); thread-safe
def close_task_store() -> None:      # closes the process store if it was built
```

`create`, `list`, `count` and `check` call `ensure_schema()` first while it has not succeeded yet (an outage at startup must not leave the process without its table). `__len__` is removed (`count()` replaces it; a hidden query behind `len()` surprises).

Create, in one transaction:

```text
ensure_schema()
LOCK TABLE tasks IN EXCLUSIVE MODE
SELECT count(*), coalesce(max(id), 0) FROM tasks          -> n, top
if n >= max_tasks: raise TaskLimitReachedError             (transaction rolls back)
INSERT INTO tasks (id, title, due_date) VALUES (top + 1, %s, %s) RETURNING id, title, due_date
```

### App wiring

- `GET /ready(store = Depends(get_task_store))`: `store.check()` then `200 {"status": "ready"}`; on `TaskStoreUnavailableError` `503 {"status": "not ready"}` and a structlog warning `ready_check_failed` with the exception class name (never the conninfo).
- Lifespan: on startup resolve the store as `app.dependency_overrides.get(get_task_store, get_task_store)()` (so tests that start the app with `with TestClient(app)` use their store) and call `ensure_schema()`, logging `schema_not_ready` and continuing on `TaskStoreUnavailableError`; on shutdown `close_task_store()`.
- Routes: `except TaskStoreUnavailableError: raise HTTPException(503, detail=UNAVAILABLE_DETAIL)`; log `tasks_unavailable` (warning, exception class only).

### Test hook (for the testers)

`tests/conftest.py` provides these fixtures (all added by plan task t2; t1 only installs psycopg and the devbox `postgresql@16`):

| Fixture | Scope | What it gives |
|---|---|---|
| `postgres_url` | session | URL of a test database. `TEST_DATABASE_URL` when set; else a throwaway cluster: `initdb -U postgres -A trust -E UTF8 --no-locale` in a temp dir, started with `pg_ctl -w` on `127.0.0.1:<free port>`, unix sockets off, `fsync=off`; URL `postgresql://postgres@127.0.0.1:<port>/postgres`; stopped (`pg_ctl stop -m immediate`) and deleted at session end. Started only when a test needs it. |
| `empty_database_url` | function | a new empty database `test_<uuid hex>` on the same server; dropped `WITH (FORCE)` afterwards. For "empty database" and "same database, new process" tests. |
| `make_store` | function | factory `make_store(url: str, *, max_tasks: int = MAX_TASKS) -> TaskStore`, one "service process"; all closed at teardown. |
| `task_store` | function, autouse | skipped for tests marked `smoke` (yields `None`, so `devbox run smoke` needs no database). Else `DROP TABLE IF EXISTS tasks` on `postgres_url`, `TaskStore(postgres_url)`, installed as `app.dependency_overrides[get_task_store]`; removed and closed afterwards. |
| `client` | function | `TestClient(app)` (unchanged). |

How the criteria are reached in tests:

- AC-002.1 restart: create through the API, then `app.dependency_overrides[get_task_store] = lambda: new` with `new = make_store(postgres_url)` after `task_store.close()`; `GET /tasks` returns the same list.
- AC-002.2: `store = make_store(empty_database_url)`, override, then `GET /ready` is `200` and `GET /tasks` is `[]`; the table `tasks` exists afterwards (query `information_schema.tables` with psycopg).
- AC-002.3 two processes: two stores from `make_store(postgres_url)`; switch the override between them, or call `create` from threads on both; ids are `1..n`, unique, each `max + 1`.
- AC-002.4 / AC-002.5 outage: `with OutageProxy.for_url(postgres_url) as proxy:` (`scripts/outage_proxy.py`), `store = make_store(proxy.url)`, override; `proxy.cut()`: `POST`/`GET /tasks` answer `503` with the exact detail in under 5 s, `/ready` `503`, `/health` `200`, no row added (count through `task_store`); `proxy.restore()`: poll `/ready` until `200` (allow up to 15 s: the pool reconnects in the background with backoff).
- AC-002.6: `task_store.ensure_schema()`, then seed with one statement `INSERT INTO tasks SELECT g, 't' || g, NULL FROM generate_series(1, 10000) g` (psycopg connection to `postgres_url`, closed in a `finally`); `POST /tasks` through either of two stores answers `409`; `count()` stays 10,000. Concurrency: with 9,999 rows, two threads on two stores create at once: exactly one `201`, one `409`.
- The 001 tests of the superseded AC-001.7 (`test_restart_loses_tasks`, calls `TaskStore()`) and AC-001.8 (10,000 `create` calls) in `tests/test_tasks.py` are replaced by the AC-002.1 and AC-002.6 tests (tester, acceptance mode).

## Contract

Request and response shapes of spec 001 are unchanged (system A2); the binding contract is the spec's `## Contract`. In full:

`POST /tasks`, body `application/json` `{"title": str, "due_date": "YYYY-MM-DD" | null}` (`due_date` optional; unknown fields ignored):

| Status | Body | When |
|---|---|---|
| `201` | `{"id": int, "title": str, "due_date": "YYYY-MM-DD" \| null}` | created; `id` = highest stored id + 1, first is 1 (AC-002.3) |
| `422` | `{"detail": [{"type": str, "loc": ["body", "title" \| "due_date"], "msg": str, "input": ...}]}` | 001 rules; plus `title` containing `\u0000` (`type: value_error`) |
| `409` | `{"detail": "Task limit of 10,000 reached"}` | 10,000 rows stored, counted in the database (AC-002.6) |
| `503` | `{"detail": "Tasks are temporarily unavailable. Try again later."}` | database unreachable or timed out; within 5 s; nothing stored (AC-002.4) |

`GET /tasks`: `200` JSON array of task objects ordered by `id` ascending, `[]` when empty (AC-002.1, AC-002.2); `503` with the body above (AC-002.4).

`GET /ready`: `200 {"status": "ready"}` when the database answers within 2 s (schema ensured); else `503 {"status": "not ready"}` (AC-002.5). `GET /health`: always `200 {"status": "ok"}`.

No events. No authentication.

Environment: `DATABASE_URL` (libpq URL, e.g. `postgresql://host:5432/<db>`), or `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD` when `DATABASE_URL` is unset. Both are injected by the gitops entry's `uses: postgres`; nothing new is needed there.

## Data

Table `tasks`, created by `TaskStore.ensure_schema()`:

```sql
CREATE TABLE IF NOT EXISTS tasks (
    id       integer PRIMARY KEY CHECK (id >= 1),
    title    text    NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
    due_date date
);
```

The primary key on `id` keeps `ORDER BY id` and `max(id)` index-backed. At most 10,000 rows (AC-002.6). No data migration: the in-memory tasks of 001 were never persisted.
