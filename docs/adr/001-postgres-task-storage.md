# ADR-001: Postgres task storage

**Status:** Proposed (2026-12-17)

## Context

Spec 002 moves tasks from process memory to Postgres so they survive restarts and are shared by two replicas. The system plan provides the database through `uses: postgres` env. Ids ("highest id plus 1") and the 10,000-task limit must stay exact across processes, and a database outage must answer `503` within 5 s, never hang.

## Decision

Store tasks in Postgres via psycopg 3 and psycopg_pool; the service creates its schema itself with idempotent DDL under an advisory lock; no ORM or Alembic until a schema change needs a migration

## Consequences

- Easier: no migration tooling to run in the deployment; replicas starting together do not race on the catalog; creates are exact across replicas through a table lock.
- Harder: every create serialises across replicas (acceptable at this scale); tests need a real Postgres (devbox package `postgresql@16`, or `TEST_DATABASE_URL`).
- A later schema change must introduce migrations (Alembic) instead of extending the startup DDL.
