# Architecture decision records

| ADR | Decision |
|---|---|
| [001](001-postgres-task-storage.md) | Store tasks in Postgres via psycopg 3 and psycopg_pool; the service creates its schema itself with idempotent DDL under an advisory lock; no ORM or Alembic until a schema change needs a migration |
