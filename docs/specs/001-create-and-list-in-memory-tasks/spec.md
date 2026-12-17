---
spec_id: 001-create-and-list-in-memory-tasks
title: Create and list in-memory tasks
status: done
priority: P1
shape: service-python
---

# 001 — Create and list in-memory tasks

## Problem

The Task API offers only health and metrics today: a client has no way to record a task or see the tasks recorded so far. Users of the task board need to capture tasks with a title and, when it matters, a due date, and read them back. This first slice keeps tasks in memory only, so that clients can build against the API shape before any storage is chosen.

## Stories

As an API client, I want to create a task with a title and an optional due date, so that the work I need to do is recorded.

As an API client, I want to list all tasks created so far, so that I can show them on the task board.

## Acceptance criteria

- **AC-001.1** Given the service is running, when a client sends `POST /tasks` with JSON `{"title": "Buy milk", "due_date": "2027-01-15"}`, then the response is `201` with JSON `{"id": <integer>, "title": "Buy milk", "due_date": "2027-01-15"}`, where `id` is unique among the tasks of the running service. (smoke)
- **AC-001.2** Given the service is running, when a client sends `POST /tasks` with only `{"title": "Call Anna"}` or with `"due_date": null`, then the response is `201` and the returned task has `"due_date": null`.
- **AC-001.3** Given the service is running, when a client sends `POST /tasks` with the `title` missing, not a string, empty, only whitespace, or longer than 200 characters, then the response is `422`, no task is created, and the error names the field `title`.
- **AC-001.4** Given the service is running, when a client sends `POST /tasks` with a `due_date` that is not a calendar date in `YYYY-MM-DD` form (for example `"15.01.2027"`, `"2027-02-30"` or `"tomorrow"`), then the response is `422`, no task is created, and the error names the field `due_date`.
- **AC-001.5** Given tasks "A", "B" and "C" were created in that order, when a client sends `GET /tasks`, then the response is `200` with a JSON array of exactly those three tasks, oldest first, each with `id`, `title` and `due_date` as returned on creation. (smoke)
- **AC-001.6** Given no task has been created since the service started, when a client sends `GET /tasks`, then the response is `200` with an empty JSON array `[]`.
- ~~**AC-001.7**~~ superseded by AC-002.1 on 2026-12-17: Given tasks were created and the service is then restarted, when a client sends `GET /tasks`, then the response is `200` with `[]`.
- ~~**AC-001.8**~~ superseded by AC-002.6 on 2026-12-17: Given the service already holds 10,000 tasks, when a client sends a valid `POST /tasks`, then the response is `409` with a message saying the task limit of 10,000 is reached, and `GET /tasks` still returns 10,000 tasks.

## Non-goals

- ~~Persistent storage; tasks survive no restart and are not shared between replicas.~~ superseded by spec 002 on 2026-12-17
- Reading, updating, completing or deleting a single task.
- Filtering, sorting options, search or pagination of the list.
- Authentication or access control: anyone who can reach the service may create and list tasks (decided 2026-12-17).
- Users or ownership of tasks.
- Any field beyond `title` and `due_date` (description, status, priority, time of day).

## Assumptions

- **A1** The task id is an integer, starting at 1 and increasing by 1 per created task (other option: a UUID string; affects AC-001.1, AC-001.5).
- **A2** The due date is a calendar date in ISO `YYYY-MM-DD` form without time or time zone, and dates in the past are accepted (other option: ISO date-time, or rejecting past dates; affects AC-001.1, AC-001.4).
- **A3** The title is stored exactly as sent; titles that are empty or only whitespace are rejected, and the maximum is 200 characters (other option: trim whitespace, other limit; affects AC-001.3).
- **A4** Invalid input answers with the framework's standard `422` validation error, whose entries name the offending field (other option: a custom error body; affects AC-001.3, AC-001.4).
- **A5** The list is ordered by creation, oldest first (other option: by due date, or newest first; affects AC-001.5).
- **A6** Unknown extra fields in the create request are ignored (other option: rejected with `422`; affects AC-001.1).
- **A7** The store holds at most 10,000 tasks to keep memory bounded; beyond that creation answers `409` (other option: no limit, or evicting the oldest task; affects AC-001.8).
- ~~**A8** All tasks are lost on restart, and each replica holds its own tasks (other option: persistent storage in a later spec; affects AC-001.7).~~ superseded by spec 002 on 2026-12-17

## Open questions

- ~~May anyone who can reach the service create and list tasks without authentication? (suggested: yes, no authentication in this in-memory slice; affects AC-001.1, AC-001.5)~~ Answered 2026-12-17: yes, no authentication in this in-memory slice; folded into the non-goals.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-17 created
- 2026-12-17 priority P1 proposed: P1: normal bug or feature
- 2026-12-17 open question on authentication answered (none in this slice); added as a non-goal
- 2026-12-17 approved
- 2026-12-17 building
- 2026-12-17 done
- 2026-12-17 AC-001.7 superseded by AC-002.1
- 2026-12-17 AC-001.8 superseded by AC-002.6
- 2026-12-17 non-goal "Persistent storage" and assumption A8 struck, superseded by spec 002
