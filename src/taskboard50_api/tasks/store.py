"""Postgres-backed task store."""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from datetime import date
from typing import Final

import psycopg
from psycopg_pool import ConnectionPool, PoolTimeout

MAX_TASKS: Final = 10_000
CONNECT_TIMEOUT_S: Final = 3
STATEMENT_TIMEOUT_MS: Final = 3_000
POOL_TIMEOUT_S: Final = 3.0
READY_TIMEOUT_S: Final = 2.0
SCHEMA_LOCK_ID: Final = 5_002_000_050_001

_DDL: Final = """
CREATE TABLE IF NOT EXISTS tasks (
    id integer PRIMARY KEY CHECK (id >= 1),
    title text NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
    due_date date
)
"""


@dataclass(frozen=True)
class Task:
    """A stored task."""

    id: int
    title: str
    due_date: date | None


class TaskLimitReachedError(Exception):
    """Raised when the store already holds the maximum number of tasks."""


class TaskStoreUnavailableError(Exception):
    """Raised when the database cannot be reached in time."""


_UNAVAILABLE: Final = (psycopg.OperationalError, psycopg.InterfaceError, PoolTimeout)


class TaskStore:
    """Tasks in a Postgres table, shared by every process on the same database."""

    def __init__(self, conninfo: str, *, max_tasks: int = MAX_TASKS) -> None:
        self._max_tasks = max_tasks
        self._schema_ready = False
        self._schema_lock = threading.Lock()
        self._pool = ConnectionPool(
            conninfo,
            min_size=1,
            max_size=10,
            timeout=POOL_TIMEOUT_S,
            open=False,
            check=ConnectionPool.check_connection,
            kwargs={
                "connect_timeout": CONNECT_TIMEOUT_S,
                "options": f"-c statement_timeout={STATEMENT_TIMEOUT_MS}",
                "tcp_user_timeout": STATEMENT_TIMEOUT_MS,
                "application_name": "taskboard50-api",
            },
        )
        self._pool.open(wait=False)

    def __deepcopy__(self, memo: dict[int, object]) -> TaskStore:
        # A store owns a pool; FastAPI deep-copies parameter defaults, and a copy must stay shared.
        return self

    def ensure_schema(self) -> None:
        """Create the tables if missing; safe when several processes start at once."""
        if self._schema_ready:
            return
        with self._schema_lock:
            if self._schema_ready:
                return
            try:
                with self._pool.connection() as conn, conn.transaction():
                    conn.execute("SELECT pg_advisory_xact_lock(%s)", (SCHEMA_LOCK_ID,))
                    conn.execute(_DDL)
            except _UNAVAILABLE as err:
                raise TaskStoreUnavailableError(str(err)) from err
            self._schema_ready = True

    def create(self, title: str, due_date: date | None) -> Task:
        """Add a task with id = highest id + 1. Raise when the limit is reached."""
        self.ensure_schema()
        try:
            with self._pool.connection() as conn, conn.transaction():
                conn.execute("LOCK TABLE tasks IN EXCLUSIVE MODE")
                row = conn.execute("SELECT count(*), coalesce(max(id), 0) FROM tasks").fetchone()
                if row is None:
                    raise RuntimeError("task count query returned no row")
                count, top = row
                if count >= self._max_tasks:
                    raise TaskLimitReachedError
                created = conn.execute(
                    "INSERT INTO tasks (id, title, due_date) VALUES (%s, %s, %s)"
                    " RETURNING id, title, due_date",
                    (top + 1, title, due_date),
                ).fetchone()
                if created is None:
                    raise RuntimeError("task insert returned no row")
                return Task(id=created[0], title=created[1], due_date=created[2])
        except _UNAVAILABLE as err:
            raise TaskStoreUnavailableError(str(err)) from err

    def list(self) -> list[Task]:
        """Return all tasks, oldest first."""
        self.ensure_schema()
        try:
            with self._pool.connection() as conn:
                rows = conn.execute("SELECT id, title, due_date FROM tasks ORDER BY id").fetchall()
        except _UNAVAILABLE as err:
            raise TaskStoreUnavailableError(str(err)) from err
        return [Task(id=r[0], title=r[1], due_date=r[2]) for r in rows]

    def count(self) -> int:
        """Return the number of stored tasks."""
        self.ensure_schema()
        try:
            with self._pool.connection() as conn:
                row = conn.execute("SELECT count(*) FROM tasks").fetchone()
        except _UNAVAILABLE as err:
            raise TaskStoreUnavailableError(str(err)) from err
        if row is None:
            raise RuntimeError("task count query returned no row")
        return int(row[0])

    def check(self) -> None:
        """Raise TaskStoreUnavailableError unless the database answers promptly."""
        self.ensure_schema()
        try:
            with self._pool.connection(timeout=READY_TIMEOUT_S) as conn:
                conn.execute("SELECT 1")
        except _UNAVAILABLE as err:
            raise TaskStoreUnavailableError(str(err)) from err

    def close(self) -> None:
        """Close the pool; calling it again does nothing."""
        self._pool.close()


_store: TaskStore | None = None
_store_lock = threading.Lock()


def get_task_store() -> TaskStore:
    """Return the process store, created on first use from DATABASE_URL."""
    global _store  # noqa: PLW0603
    with _store_lock:
        if _store is None:
            _store = TaskStore(os.environ.get("DATABASE_URL", ""))
        return _store


def close_task_store() -> None:
    """Close and forget the process store."""
    global _store  # noqa: PLW0603
    with _store_lock:
        if _store is not None:
            _store.close()
            _store = None
