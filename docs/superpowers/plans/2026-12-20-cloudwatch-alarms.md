# CloudWatch Alarms Implementation Plan

**Status:** approved by the owner on 2026-12-20 (the SNS topic and the alarms in this plan). Not started: it runs when the owner asks.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Send an email when the deployed app logs errors at a rate that means something is broken.

**Architecture:** The containers already send JSON logs to the CloudWatch log group `dish-finder` (`docker-compose.aws.yml`). A metric filter counts log lines with `"level": "ERROR"` per service. One alarm per service sends a message to an SNS topic with an email subscription. The resources are created by an idempotent script, `infra/alarms/alarms.sh`, with stub tests like `infra/deploy/test_deploy.py`.

**Tech Stack:** AWS CloudWatch (metric filters, alarms), SNS, bash, the AWS CLI on the server or your machine.

**Spec:** `docs/spec.md` §11, stretch: "CloudWatch alarms (5xx rate, DLQ depth)". The spec names 5xx rate; this plan uses ERROR-level log lines instead, because the app does not emit a 5xx metric. **Ruling:** ERROR lines are the proxy for 5xx, so the alarm also fires on unexpected exceptions, not only on HTTP 500 responses.

## Global Constraints

- Approved 2026-12-20: the SNS topic, the metric filters and the alarms in this plan. Any other new AWS resource still needs the owner's approval (`docs/spec.md` and README workflow rule).
- Secrets: the email address for the subscription is not written to the repo. It is passed as an argument.
- Costs: alarms and metric filters cost a few cents a month; record the figure in `docs/runbooks/00-overview.md`.

## Review Focus

1. A log line that contains the word "error" but is INFO (for example "no errors found") must not count. Expected: only `"level": "ERROR"` counts.
2. The database outage path logs one ERROR per request (`logger.exception` in `errors.py`). Expected: the alarm fires once per window, not once per request, and the email says so.
3. The SNS email is not confirmed. Expected: the script prints that the subscription must be confirmed, and the alarm state is `INSUFFICIENT_DATA` until then.
4. The log group does not exist yet. Expected: the script fails with a clear message, not a silent success.
5. Re-running the script. Expected: no duplicate filters or alarms.

## Tasks

### Task 1: Alarm script with stub tests

**Files:**
- Create: `infra/alarms/alarms.sh`
- Create: `infra/alarms/test_alarms.py`

**Interfaces:**
- Consumes: the log group name `dish-finder` (created in runbook 06).
- Produces: `alarms.sh <email>`; creates topic `dish-finder-alerts`, a subscription for `<email>`, one metric filter per service (`catalog`, `profile`, `recommender`, `web`) with pattern `{ $.level = "ERROR" }`, and one alarm per filter.

- [ ] **Step 1: Write the failing test** (stubbed `aws` command, as in `test_deploy.py`)

```python
def test_alarm_counts_only_error_level_lines(self):
    self.run_alarms("ops@example.com")
    filters = [c for c in self.calls() if "put-metric-filter" in c]
    assert all('$.level = "ERROR"' in c for c in filters)

def test_rerun_does_not_duplicate(self):
    self.run_alarms("ops@example.com"); self.run_alarms("ops@example.com")
    assert len([c for c in self.calls() if "create-topic" in c]) == 2  # idempotent calls, no new resources (checked by stub state)
```

- [ ] **Step 2: Run the tests and see them fail**

Run: `python3 -m unittest discover -s infra/alarms -v`
Expected: FAIL (script does not exist).

- [ ] **Step 3: Implement `alarms.sh`**

Usage: `bash infra/alarms/alarms.sh <email>`. Uses `set -euo pipefail`, checks the log group exists first, reads the email from `$1` only. One line on the approach: `put-metric-filter` and `put-metric-alarm` are upserts, so the script can be rerun.

- [ ] **Step 4: Run the tests and see them pass**

Run: same command. Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add infra/alarms
git commit -m "feat(infra): CloudWatch error alarms script with stub tests"
```

### Task 2: Runbook

**Files:**
- Create: `docs/runbooks/13-alarms.md`
- Modify: `docs/runbooks/00-overview.md` (cost line)

- [ ] **Step 1:** Write the runbook: what the alarm does, the command, confirming the subscription, how to test it (a deliberate ERROR line is not added to the app; use the alarm's "test" in the console), what to do when it fires.
- [ ] **Step 2:** Check the runbook follows the existing format (What / Why / Steps / Check / Cost / Undo).
- [ ] **Step 3: Commit**

**Ruling (not a test):** latency alarms are not in this plan. The app does not log request durations, so adding them is a separate task.

## Deferred and open

- A 5xx metric from the ALB (`HTTPCode_Target_5XX_Count`) would catch errors the app does not log. Not in this plan; add it if the ERROR-based alarm misses real failures.
