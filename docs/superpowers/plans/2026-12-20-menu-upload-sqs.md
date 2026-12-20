# Menu Upload via SQS Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A restaurant uploads a menu; the request returns at once, and the dishes are enriched and embedded in the background, then published, so they can be recommended.

**Architecture:** The Catalog service gets `POST /restaurants/{id}/menus` (writes an `menu_upload` row, sends its id to SQS, returns 202). A worker runs as a second command of the Catalog image, polls the queue, and processes one upload at a time: enrich, embed, insert dishes as `published = false`, then set them published when the whole upload succeeds. Failed messages go to a dead-letter queue after three receives.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic (catalog schema), boto3 (SQS), the existing `seed/enrich.py` and `libs/embeddings`.

**Spec:** `docs/spec.md` §11, stretch: "Menu upload → SQS → worker (idempotent, DLQ after 3 retries); a dish isn't recommended until enriched". This plan follows that line. The spec's `dish.published` field is the "not recommended until enriched" gate.

## Global Constraints

- Ask before adding a new AWS resource or a heavy dependency (`docs/spec.md` / README workflow rule). Task 1 creates an SQS queue and a DLQ and starts only after your approval. No new service: the worker is a command of the Catalog image.
- Exclusions are enforced in code (README rule 1); the worker does not change the recommender's filters.
- Vocabulary is closed (README rule 5): an uploaded tag outside the enums is rejected, never stored.
- Errors are RFC 9457 (README rule 8).
- Tests never call SQS or Bedrock: use fake clients (README rule 10).

## Review Focus

1. The same SQS message is delivered twice. Expected: the upload is processed once (status check before work).
2. A menu row has a tag outside the vocabulary. Expected: the upload is rejected with `VALIDATION`, nothing published.
3. The worker crashes halfway through an upload. Expected: no dish is published; the message is retried and the upload completes once.
4. The upload names a restaurant id that does not exist or is not the caller's. Expected: `NOT_FOUND`, nothing queued. (The demo has one user, so ownership is a noted limit.)
5. A payload larger than the limit. Expected: `VALIDATION` before anything is stored. Limit: 1 MB JSON, a ruling so the DB row stays small.

## Tasks

### Task 1: Queue and dead-letter queue (after approval)

**Files:**
- Create: `infra/sqs/queues.sh` (idempotent creation of `dish-finder-menu-uploads` and `dish-finder-menu-uploads-dlq`, redrive after 3 receives)
- Create: `infra/sqs/test_queues.py` (stub tests)

- [ ] **Step 1: Write the failing test** (redrive `maxReceiveCount` is 3, DLQ is wired)
- [ ] **Step 2: Run it and see it fail**
- [ ] **Step 3: Implement the script**
- [ ] **Step 4: Run and see it pass**
- [ ] **Step 5: Commit**

### Task 2: Upload table and endpoint

**Files:**
- Create: `services/catalog/migrations/versions/0004_menu_upload.py`
- Modify: `services/catalog/app/models.py`, `services/catalog/app/routes.py`, `services/catalog/app/schemas.py`
- Test: `services/catalog/tests/test_menu_upload_api.py`

**Interfaces:**
- Produces: table `menu_upload(id, restaurant_id, status [pending|done|failed], attempts, payload jsonb, created_at)`; `POST /restaurants/{id}/menus` body `{"dishes": [{"name", "description", "price", "tags": ["group:value"]}]}` → 202 `{"upload_id"}`; a `SqsPublisher` protocol with `publish(upload_id: int) -> None`.

- [ ] **Step 1: Write the failing tests** (202 on valid body; `VALIDATION` on a bad tag; `NOT_FOUND` on an unknown restaurant; `VALIDATION` above 1 MB)
- [ ] **Step 2: Run them and see them fail**
- [ ] **Step 3: Implement the migration (with `schema=current_schema()` per the migration rule in README) and the route**
- [ ] **Step 4: Run them and see them pass**
- [ ] **Step 5: Commit**

### Task 3: Idempotent worker

**Files:**
- Create: `services/catalog/app/worker.py`
- Test: `services/catalog/tests/test_worker.py`

**Interfaces:**
- Consumes: `SqsPublisher` from Task 2 and a `SqsReceiver` protocol: `receive() -> list[Message]`, `delete(message)`.
- Produces: `process_upload(session, upload_id: int, enrich, embed) -> None`; `run_forever(receiver, ...)` as the container command (`python -m app.worker`).

- [ ] **Step 1: Write the failing tests**

```python
def test_duplicate_message_is_processed_once(fake_db, fake_enrich, fake_embed):
    process_upload(fake_db, upload_id=1, enrich=fake_enrich, embed=fake_embed)
    process_upload(fake_db, upload_id=1, enrich=fake_enrich, embed=fake_embed)
    assert fake_enrich.calls == 1

def test_failure_publishes_nothing_and_leaves_upload_retryable(fake_db, failing_embed):
    with pytest.raises(RuntimeError):
        process_upload(fake_db, upload_id=1, enrich=..., embed=failing_embed)
    assert published_count(fake_db) == 0
```

- [ ] **Step 2: Run them and see them fail**
- [ ] **Step 3: Implement `process_upload`** (one transaction: insert dishes as unpublished, then publish all in the same transaction; mark `done`). Reuse the enrichment functions in `app/seed/` rather than copying them.
- [ ] **Step 4: Run them and see them pass**
- [ ] **Step 5: Commit**

### Task 4: Container command and runbook

**Files:**
- Modify: `infra/docker-compose.yml` (a `catalog-worker` service using the catalog image, command `python -m app.worker`, no published port)
- Modify: `infra/check-compose.py` (the new service must not publish a port and must depend on no postgres container)
- Create: `docs/runbooks/14-menu-upload.md`

- [ ] **Step 1:** Add the service; `python3 infra/check-compose.py` passes.
- [ ] **Step 2:** Runbook: queue, DLQ, how to see a stuck upload, how to replay from the DLQ.
- [ ] **Step 3: Commit**

## Deferred and open

- Ownership: the demo has one user and no restaurant accounts, so any caller can upload to any restaurant. Known limit for the demo only.
- The recommender sees new dishes after its 5-minute snapshot refresh (D50), not immediately.
