# Minor Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the small open items from the M-milestone reviews that are not part of a larger plan.

**Architecture:** Each task is one independent fix with its own test. No task changes a public API or the deployed stack.

**Tech Stack:** Python 3.12, SQLAlchemy 2, psycopg 3, FastAPI, pytest (`libs/common`).

**Spec:** none. These are review minors recorded in `docs/plan.md`.

## Global Constraints

- Errors are RFC 9457 `application/problem+json` with the stable codes `VALIDATION`, `NOT_FOUND`, `CONFLICT`, `UNAVAILABLE`, `INTERNAL` (`docs/spec.md` NFR7).
- Database errors never return the driver's message: it can hold a host name or a user name (`errors.py` comment).
- Tests never call real services (README rule 10).

## Review Focus

1. A wrong password reaches the app as a database error and returns 503 `UNAVAILABLE`, which looks like an outage. Expected after Task 1: a configuration error, not an outage.
2. A real outage (connection refused, pool timeout) must still return 503. Expected: unchanged.
3. The driver's message with a host name must not reach the response. Expected: the response has the fixed text only.

## Tasks

### Task 1: Classify database errors by SQLSTATE

**Ruling (decided 2026-12-20 by the owner: classify the error):** a configuration error (wrong password, missing database, invalid authorization) is a server misconfiguration, so it returns 500 `INTERNAL`, not 503. Outages keep 503. Unknown database errors keep their current handling.

**Files:**
- Modify: `libs/common/src/dish_common/errors.py`
- Test: `libs/common/tests/test_errors.py`

**Interfaces:**
- Produces: `def database_error_sqlstate(exc: Exception) -> str | None`: returns `exc.orig.sqlstate` (psycopg 3) or `None` when the driver did not set one.
- Constants: `CONFIG_SQLSTATES = {"28P01", "28000", "3D000"}` (invalid password, invalid authorization, database does not exist).

- [ ] **Step 1: Confirm the attribute name** on the installed psycopg (research step, no code): `cd libs/common && uv run python -c "import psycopg, inspect; print(psycopg.__version__)"` and check that `psycopg.errors.InvalidPassword` has a `sqlstate` class attribute. Expected: the attribute exists; if not, use `exc.orig.diag.sqlstate`.

- [ ] **Step 2: Write the failing tests**

```python
def test_wrong_password_is_500_without_details() -> None:
    response = _client().get("/db-auth")          # raises OperationalError with sqlstate 28P01
    body = _assert_problem(response, 500, "INTERNAL")
    assert "rds-host" not in response.text

def test_missing_database_is_500() -> None:
    _assert_problem(_client().get("/db-missing"), 500, "INTERNAL")   # sqlstate 3D000

def test_connection_refused_is_still_503() -> None:
    _assert_problem(_client().get("/db-down"), 503, "UNAVAILABLE")   # no sqlstate, unchanged
```

Add the three routes to `_app_with_routes()` (raising `OperationalError` whose `orig` carries the sqlstate, as the existing `/db-down` route does).

- [ ] **Step 3: Run them and see the first two fail**

Run: `cd libs/common && uv run pytest tests/test_errors.py -v`
Expected: the wrong-password and missing-database tests FAIL (503 returned).

- [ ] **Step 4: Implement** `database_error_sqlstate`, and in the `OperationalError` handler return the INTERNAL problem when the sqlstate is in `CONFIG_SQLSTATES`. Log the error (as today) with `logger.exception`.

- [ ] **Step 5: Run the tests and see them pass**

Run: `cd libs/common && uv run pytest -q`. Expected: all pass (30 tests before, plus three).

- [ ] **Step 6: Commit**

```bash
git add libs/common/src/dish_common/errors.py libs/common/tests/test_errors.py
git commit -m "fix(errors): a database configuration error is 500, not 503"
```

## Deferred and open

- Other review minors are added here as new tasks when the owner asks for them.
