# Verification — 002 Persist tasks in Postgres

**Commit:** 7e05bc3 · **Base:** 69aa3ab · **Trace:** 7/7 criteria named by tests (`cplat spec trace 002`: missing none)

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-002.1 | met | `tests/test_tasks.py::test_tasks_survive_a_restart` | `src/taskboard50_api/tasks/store.py:115` (list `ORDER BY id`), `store.py:92` (insert), `store.py:155` | creates 3 tasks, closes the store ("stop"), opens a new store on the same database ("start"); asserts `200`, identical list, ids ascending, titles and due dates unchanged |
| AC-002.2 | met | `tests/test_tasks_postgres.py::test_empty_database_gets_its_tables` | `store.py:77` (`ensure_schema`, advisory-locked DDL), `store.py:137` (`check` ensures schema), `src/taskboard50_api/main.py:31` (lifespan), `main.py:61` | asserts no `tasks` table before, `/ready` `200 {"status": "ready"}`, `GET /tasks` `200 []`, table exists afterwards. The test reaches table creation through `/ready` (TestClient without lifespan); startup creation in the lifespan is the same `ensure_schema` |
| AC-002.3 | met | `tests/test_tasks_postgres.py::test_two_processes_share_tasks_and_ids`, `::test_next_id_is_highest_existing_id_plus_one[0,1]`, `::test_concurrent_creates_through_two_processes_keep_ids_unique` | `store.py:96-111` (`LOCK TABLE ... EXCLUSIVE`, `max(id)+1`) | alternating creators, both readers see every task, ids `1..6`; with ids 1 and 5 seeded the next id is 6 then 7 through either store; 20 concurrent creates give exactly `1..20` |
| AC-002.4 | met | `tests/test_tasks_postgres.py::test_database_down_answers_503_and_creates_nothing`, `::test_database_down_at_the_first_request_answers_503` | `src/taskboard50_api/tasks/api.py:19-24,37,50`, `store.py:47,112` (OperationalError/InterfaceError/PoolTimeout wrapped), timeouts `store.py:15-17` | `POST` and `GET` each `503` with the exact JSON body in under 5 s; row count stays 1 after the cut |
| AC-002.5 | met | `tests/test_tasks_postgres.py::test_ready_follows_the_database_and_health_stays_ok` | `main.py:61-71`, `store.py:137-144` (2 s pool wait), `main.py:55` (`/health` untouched) | `/ready` 200 -> cut -> 503 while `/health` 200 `{"status": "ok"}` -> restore -> `/ready` 200 within 15 s without restart |
| AC-002.6 | met | `tests/test_tasks.py::test_limit_reached_returns_409_through_either_process`, `::test_limit_counted_across_processes_when_created_concurrently` | `store.py:97-103`, `api.py:35-36` | 10,000 seeded rows: `409` with the exact detail through both stores, `GET /tasks` exactly 10,000 each time; 9,999 rows and two concurrent creators: exactly one created, one limit, count 10,000 |
| AC-002.7 | met | `tests/test_tasks.py::test_invalid_title_rejected[8 cases]`, `::test_invalid_due_date_rejected[7 cases]`, `::test_list_empty` | `src/taskboard50_api/tasks/schemas.py` (unchanged 001 rules, plus NUL check), `api.py:43` | the 001 test bodies are unchanged (only the criterion tag moved); they assert `422`, `loc` naming `title`/`due_date`, no task created, and `200 []` against the Postgres store, as AC-001.3/AC-001.4/AC-001.6 state |

## Non-goals

The spec lists none. No web UI, authentication or template-owned layout code was changed; `/health`, `/ping`, `/metrics` are unchanged. No default credential in code: conninfo is `os.environ.get("DATABASE_URL", "")` (`store.py:160`). ✔

## Deviations from the plan

- Spec 001 trace broken (not acceptable as is): retagging `test_invalid_due_date_rejected` and `test_list_empty` from `AC-001.4`/`AC-001.6` to `AC-002.7` leaves active criteria AC-001.4 and AC-001.6 without any test (`cplat spec trace 001` exits 1, missing `[AC-001.4, AC-001.6]`); AC-001.3 keeps only the positive 200-char test. Fix: name both criteria on those tests (e.g. `# AC-001.4, AC-002.7`), which adds a tag and loosens nothing.
- `tests/test_tasks.py`, `tests/test_tasks_postgres.py` are in no task's `files`: acceptable, written by the tester in acceptance mode as design.md "Test hook" foresees.
- `docs/adr/001-postgres-task-storage.md`, `docs/adr/README.md`: in no task's `files`; acceptable, the ADR design.md requires.
- `contract/001-persist-tasks-in-postgres-and-show-and.json`, `docs/specs/002-*/spec.md|design.md|plan.md`, `docs/backlog.md`: spec/plan phase artefacts; acceptable. `docs/backlog.md` still shows 002 as `approved` with 6 criteria (generated index, stale; rerun `cplat spec index`).
- `store.py:73` `__deepcopy__` returning `self` and `PoolTimeout` listed explicitly in the wrapped errors: not in design.md, consistent with it; acceptable.
- `tests/conftest.py` adds a `tasks_table` fixture not listed in design.md "Test hook": acceptable, test support only.
- All tasks t1-t4 are `done: true`. No `ux.md`.

## Contract

Matches the spec's `## Contract` and design.md: `201` task object, `409 {"detail": "Task limit of 10,000 reached"}`, `503 {"detail": "Tasks are temporarily unavailable. Try again later."}` on both routes, `/ready` `200 {"status": "ready"}` / `503 {"status": "not ready"}`, `/health` always `200`. The contract rules (title required/min/max) are checked by `tests/test_contract.py`, green in the CI run. ✔

**Result:** pass

## Mutation check (report only)

10 of 20 mutants tested in 88 s (time budget of 90 s, `--budget`); the score covers the tested ones.

7 of 10 mutants of the changed code were caught by the acceptance tests (70 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `src/taskboard50_api/tasks/store.py:15 3 → 4`
- `src/taskboard50_api/tasks/store.py:19 5002000050001 → 5002000050002`
- `src/taskboard50_api/tasks/store.py:159 Is → IsNot`
