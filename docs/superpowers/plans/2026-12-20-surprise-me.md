# Surprise Me Implementation Plan

**Status:** deferred by the owner on 2026-12-20. Not to be started until the owner reopens it.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A slider from "my usual" (0) to "anything" (1). The higher the value, the more of each set comes from eligible dishes outside the usual score order, chosen at random.

**Architecture:** The Recommender's `search_dishes` already filters candidates (exclusions, required and excluded tags, shown dishes) and then ranks them. With `surprise = s`, the shortlist takes `round((1 - s) * size)` dishes in score order and fills the rest at random from the remaining eligible candidates. Filtering happens before this step, so bans and diets always apply. The value is part of the suggestions request.

**Tech Stack:** Python 3.12 (Recommender `search.py`, `routes.py`, `schemas.py`), Next.js (the slider in the helper page).

**Spec:** none yet. Roadmap item. **Ruling:** random picks are a share of the shortlist rather than an extra weight in the score, because a score weight cannot guarantee that a random dish appears; a share is easy to check in a test. Revisit if the slider should feel smoother.

## Global Constraints

- Exclusions and the session's required and excluded tags are enforced in code before any ranking (README rule 1, `docs/spec.md` §5). Random picks come only from the filtered pool.
- Shown dishes are never repeated in a session (`docs/spec.md` FR10).
- The default (`surprise = 0`) must give exactly today's shortlist, so the eval is unchanged (**ruling**: the eval runs at 0).
- Validate the request value: a number from 0 to 1 (RFC 9457 `VALIDATION` otherwise).

## Review Focus

1. `surprise = 1` and a banned restaurant is eligible under the slider. Expected: never shown; a property test over random catalogs.
2. Fewer eligible dishes than the shortlist size. Expected: all eligible dishes are used, no error, no repeats.
3. A repeat request with the same session. Expected: the random dishes are not shown twice (shown set is updated).
4. Tests need reproducible picks. Expected: the random source is injectable, so tests use a seeded generator.
5. A random dish has no reason from the agent. Expected: the agent still sees the whole shortlist and writes reasons, or the plain catalog reason is used.

## Tasks

### Task 1: Shortlist with a surprise share

**Files:**
- Modify: `services/recommender/app/search.py`
- Test: `services/recommender/tests/test_search_surprise.py`

**Interfaces:**
- Produces: `search_dishes(index, ctx, size, surprise: float = 0.0, rng: random.Random | None = None) -> list[Candidate]` (the existing function gains two optional parameters).

- [ ] **Step 1: Write the failing tests**

```python
def test_surprise_zero_is_today_s_shortlist(index, ctx):
    assert search_dishes(index, ctx, 10, surprise=0.0) == search_dishes(index, ctx, 10)

def test_surprise_one_mixes_in_outside_score_order(index, ctx):
    picks = search_dishes(index, ctx, 10, surprise=1.0, rng=random.Random(1))
    assert picks != search_dishes(index, ctx, 10)

def test_surprise_never_returns_an_excluded_dish(index_with_bans, ctx):
    picks = search_dishes(index_with_bans, ctx, 10, surprise=1.0, rng=random.Random(2))
    assert not any(d in BANNED for d in picks)
```

- [ ] **Step 2: Run them and see them fail**

Run: `cd services/recommender && uv run --env-file ../../.env pytest tests/test_search_surprise.py -v`
Expected: FAIL (`surprise` is not a parameter).

- [ ] **Step 3: Implement**

Split the score-ordered eligible list into the top `round((1 - s) * size)` and the rest; fill the remaining slots with `rng.sample` from the rest. The restaurant rule (one dish per restaurant per set, relaxed only when needed) applies to the combined list.

- [ ] **Step 4: Run them and see them pass; run the whole suite**
- [ ] **Step 5: Commit**

### Task 2: Request field and validation

**Files:**
- Modify: `services/recommender/app/agent/state.py` (`AgentRequest.surprise: float = 0.0`), `services/recommender/app/schemas.py`, `services/recommender/app/routes.py`
- Test: `services/recommender/tests/test_api_surprise.py`

**Interfaces:**
- Consumes: `search_dishes(..., surprise, rng)` from Task 1.
- Produces: `POST /sessions/{id}/suggestions` body accepts `"surprise": 0.0..1.0`; out of range → 422 `VALIDATION`.

- [ ] **Step 1: Write the failing tests** (accepted value is used; 1.5 is rejected; omitted equals 0)
- [ ] **Step 2: Run them and see them fail**
- [ ] **Step 3: Implement the field and the pass-through**
- [ ] **Step 4: Run them and see them pass**
- [ ] **Step 5: Commit**

### Task 3: Slider in the web app

**Files:**
- Modify: the helper page under `web/app/` (the component that sends suggestions requests; find it with `grep -rn "suggestions" web/app web/components`)
- Test: `web/lib/` unit test for the value mapping (components have no unit tests, per README)

**Interfaces:**
- Produces: a range input 0–1 with labels "my usual" and "anything", sending `surprise` with each suggestions request; the value is kept for the browser tab (`sessionStorage`, like the layout choice).

- [ ] **Step 1: Write the failing unit test** for the value clamp and the stored key.
- [ ] **Step 2: Run it (`cd web && npm test`) and see it fail.**
- [ ] **Step 3: Implement the slider and the request field.**
- [ ] **Step 4: Run `npm test` and `npm run typecheck`. Expected: PASS.**
- [ ] **Step 5: Commit**

### Task 4: Eval unchanged

- [ ] **Step 1:** Confirm the eval runner uses the default (0) and that its results do not change: run the existing eval tests (`pytest tests/test_eval_*.py`). Expected: PASS, no new eval run is needed for this change.
- [ ] **Step 2:** Note in `docs/eval.md` that the slider is not measured by the eval. Commit.

## Deferred and open

- The slider's effect on quality (how often a random dish is liked) is not measured. Measuring it needs user feedback, which the demo does not collect.
- The agent may write a weaker reason for a random dish. Checked by hand in the demo, not by the eval.
