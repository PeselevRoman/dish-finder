# Automatic Rollback Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When a deploy starts the new containers and the health check then fails, put the previous containers back and report the deploy as failed.

**Architecture:** Before `docker compose build`, `deploy.sh` tags each current service image `:previous` (images named by Compose, `dish-finder-<service>`). If a health check fails after `up -d`, the script retags `:previous` as `:latest` for each service and runs `up -d --no-build` again, checks health again, and exits 1 either way so CD stays red. A failed build or migration already leaves the old containers running (D64), so this covers only the health-check case.

**Tech Stack:** bash, Docker Compose, the existing stub tests in `infra/deploy/test_deploy.py`.

**Spec:** none yet. Roadmap item. D64 in `docs/decisions.md` records the current behavior (no rollback after a failed health check).

## Global Constraints

- Migrations are forward-only. **Accepted by the owner on 2026-12-20:** a rollback restores code, not the database. This is safe only when the migration that the failed deploy applied is backward compatible with the previous code. The plan adds a rule to the runbook, not a check in code.
- The deploy lock (`DEPLOY_LOCK`, `flock -n`) stays held through the rollback.
- Secrets are never echoed (`deploy.sh` header rule).

## Review Focus

1. The very first deploy has no `:previous` image. Expected: no rollback is attempted; the script says so and exits 1, as today.
2. The rollback's own health check fails. Expected: exit 1 with the message "rollback also failed", and the containers are left as they are.
3. The failed deploy applied a migration that drops a column the old code reads. Expected: the runbook rule covers it; the script cannot detect it. Written as a known limit.
4. `up -d --no-build` after a retag uses the old image. Expected: the containers start from `:latest` (retagged), not a rebuilt image.
5. A service has no previous image (new service added). Expected: that service is skipped, the rest roll back, and the message names the skipped service.

## Tasks

### Task 1: Tag previous images before the build

**Files:**
- Modify: `infra/deploy/deploy.sh`
- Modify: `infra/deploy/test_deploy.py`

**Interfaces:**
- Produces: a shell function `tag_previous()` that runs before `"${COMPOSE[@]}" build --quiet`; for each of `catalog profile recommender web` it runs `docker tag dish-finder-<svc>:latest dish-finder-<svc>:previous` if the image exists, and records which services had one in `$APP_DIR/.rollback-services`.

- [ ] **Step 1: Write the failing test**

```python
def test_previous_images_are_tagged_before_build(self):
    self.run_deploy()
    docker = [c for c in self.calls() if c.startswith("docker ")]
    tag = next(i for i, c in enumerate(docker) if " tag " in c)
    build = next(i for i, c in enumerate(docker) if " build" in c)
    assert tag < build
```

- [ ] **Step 2: Run it and see it fail**

Run: `python3 -m unittest discover -s infra/deploy -v`
Expected: FAIL (no `tag` call).

- [ ] **Step 3: Implement `tag_previous()`**

First confirm the image names with `docker compose ... config --images` on the server before relying on them (one command, no assumption). Missing image: skip, do not fail.

- [ ] **Step 4: Run the tests and see them pass**
- [ ] **Step 5: Commit**

### Task 2: Roll back on a failed health check

**Files:**
- Modify: `infra/deploy/deploy.sh`
- Modify: `infra/deploy/test_deploy.py`

**Interfaces:**
- Produces: `rollback()`: retags `:previous` as `:latest` for the services listed in `.rollback-services`, runs `"${COMPOSE[@]}" up -d --no-build`, repeats the health loop, prints `rolled back` or `rollback also failed`, exits 1 in both cases.

- [ ] **Step 1: Write the failing tests**

```python
def test_failed_health_check_rolls_back(self):
    result = self.run_deploy(CURL_EXIT="22")
    assert result.returncode != 0
    assert any("up -d --no-build" in c for c in self.calls())
    assert "rolled back" in result.stderr + result.stdout

def test_first_deploy_without_previous_images_does_not_roll_back(self):
    result = self.run_deploy(CURL_EXIT="22", NO_PREVIOUS="1")
    assert not any("--no-build" in c for c in self.calls())
    assert result.returncode != 0
```

- [ ] **Step 2: Run them and see them fail**
- [ ] **Step 3: Implement `rollback()` and call it from the health-check failure branch**

The health loop calls `rollback` instead of `exit 1` directly; `rollback` ends the script.

- [ ] **Step 4: Run the tests and see them pass**
- [ ] **Step 5: Commit**

### Task 3: Runbook and D64

**Files:**
- Modify: `docs/runbooks/07-first-deploy-and-data.md`, `docs/runbooks/09-github-cd.md`
- Modify: `docs/decisions.md` (a new decision, after you approve it)

- [ ] **Step 1:** Write the migration rule (keep migrations backward compatible for one deploy) and what a rollback looks like in the CD log.
- [ ] **Step 2:** Add a decision entry; do not edit D64 in place.
- [ ] **Step 3: Commit**

## Deferred and open

- No rollback for a failed migration: the old containers stay running only because the migration failed before `up`, which is the existing behavior.
