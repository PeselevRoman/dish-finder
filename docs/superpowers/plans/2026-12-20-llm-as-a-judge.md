# LLM-as-a-judge Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An optional second model reads each shown reason against the dish's catalog data and replaces reasons it judges unsupported, behind the existing string guard, never instead of it.

**Architecture:** After `validate` and before `respond` in the agent graph, one extra LLM call (tool `judge_reasons`) returns a verdict per shown reason. Reasons marked unsupported are replaced with the plain catalog reason, the same fallback the string guard uses. Off by default (`JUDGE_ENABLED=false`). A judge failure keeps the reasons the string guard already accepted and logs a warning; it never fails a request.

**Tech Stack:** Python 3.12, LangGraph, Pydantic v2, the existing `LlmClient` interface, Langfuse tracing.

**Spec:** none yet. This is a roadmap item, not a spec section. Rulings below are provisional until you approve them.

## Global Constraints

- Exclusions are enforced in code, never by the LLM (README rule 1). The judge can only change reason text, never which dishes are shown.
- Validate every LLM output with Pydantic (README rule 2). A verdict for an id that is not among the shown picks is ignored.
- LLM budget: 1 call per user action; free text is 2 (README rule 7). **Ruling:** the judge adds a third call when on, so the budget rule must be amended in `docs/spec.md` before this ships.
- Every LLM call is traced in Langfuse (README rule 7).
- Tests never call real services (README rule 10): the judge is tested with `FakeLlm`.
- Timeout for the judge call: 2.5 s, the same as the agent (`AGENT_TIMEOUT_SECONDS`), no retries.

## Review Focus

1. The judge says a reason is supported when it cites a price or tag the dish does not have. Expected: the reason is replaced.
2. The judge times out or returns bad JSON. Expected: the request succeeds with the string-guard reasons, and a warning is logged.
3. The judge returns verdicts for ids that were not shown. Expected: ignored, nothing else changes.
4. The judge is off (default). Expected: no extra LLM call, byte-identical responses to today.
5. The judge replaces a reason with the catalog reason and the dish is already shown in the same set. Expected: the set is unchanged, only text differs.

## Tasks

### Task 1: Judge prompt, tool schema and output parsing

**Files:**
- Create: `services/recommender/app/agent/judge.py`
- Test: `services/recommender/tests/test_judge.py`

**Interfaces:**
- Produces: `class JudgeVerdict(BaseModel)` with `dish_id: int`, `supported: bool`; `def parse_judge_output(data: dict, shown_ids: set[int]) -> dict[int, bool]` (returns `{dish_id: supported}` for shown ids only; raises `BadOutput` on malformed JSON); `JUDGE_TOOL: ToolSpec` named `judge_reasons`.

- [ ] **Step 1: Write the failing tests**

```python
def test_parse_keeps_only_shown_ids():
    data = {"verdicts": [{"dish_id": 2, "supported": False}, {"dish_id": 99, "supported": True}]}
    assert parse_judge_output(data, shown_ids={2, 4}) == {2: False}

def test_missing_verdicts_list_is_bad_output():
    with pytest.raises(BadOutput):
        parse_judge_output({}, shown_ids={2})
```

- [ ] **Step 2: Run the tests and see them fail**

Run: `cd services/recommender && uv run --env-file ../../.env pytest tests/test_judge.py -v`
Expected: FAIL (module `app.agent.judge` does not exist).

- [ ] **Step 3: Implement `judge.py`**

Signature as in Interfaces. The prompt gives the model the dish's own fields only (name, restaurant, tags, price, description) and each reason; it never gets other dishes or the exclusions. One line on the approach: reuse the `_call_llm` pattern from `graph.py`.

- [ ] **Step 4: Run the tests and see them pass**

Run: same command. Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add services/recommender/app/agent/judge.py services/recommender/tests/test_judge.py
git commit -m "feat(agent): judge prompt, tool schema and verdict parsing"
```

### Task 2: Judge node in the agent graph

**Files:**
- Modify: `services/recommender/app/agent/graph.py`
- Modify: `services/recommender/app/settings.py` (`judge_enabled: bool = False`)
- Test: `services/recommender/tests/test_judge_graph.py`

**Interfaces:**
- Consumes: `parse_judge_output`, `JUDGE_TOOL` from Task 1.
- Produces: graph node `judge` between `validate` and `respond`, present only when `judge_enabled`; it writes the final `reasons` mapping.

- [ ] **Step 1: Write the failing tests**

```python
def test_judge_off_makes_no_extra_call(fake_graph_off):
    result = fake_graph_off.run(...)
    assert "judge_reasons" not in [c.tool for c in fake_graph_off.llm.calls]

def test_unsupported_reason_is_replaced_with_catalog_reason(fake_graph_on):
    # FakeLlm: agent picks dish 2 with "cheap pad thai"; judge says supported=False
    result = fake_graph_on.run(...)
    assert result.reasons[2] == CATALOG_REASON_FOR_2

def test_judge_failure_keeps_string_guard_reasons(fake_graph_on_judge_error):
    result = fake_graph_on_judge_error.run(...)
    assert result.source == "agent" and result.reasons[2] == "..."
```

- [ ] **Step 2: Run the tests and see them fail**

Run: `cd services/recommender && uv run --env-file ../../.env pytest tests/test_judge_graph.py -v`
Expected: FAIL (no `judge` node).

- [ ] **Step 3: Implement the node and the conditional edge**

Node runs only when `judge_enabled`; it calls `_call_llm("judge", ..., JUDGE_TOOL)`; on `None` (failure) it returns the reasons unchanged. Replacement uses the same catalog-reason function the string guard uses. Trace span `judge`.

- [ ] **Step 4: Run the tests and see them pass**

Run: same command, then `pytest` for the whole recommender suite. Expected: PASS, and no existing test changes.

- [ ] **Step 5: Commit**

```bash
git add services/recommender/app/agent/graph.py services/recommender/app/settings.py services/recommender/tests/test_judge_graph.py
git commit -m "feat(agent): optional judge node after validation"
```

### Task 3: Measure improvement against cost

**Files:**
- Modify: `services/recommender/eval/runner.py` (a `judge` flag on `run_scenario`)
- Create: `services/recommender/eval/judge_labels.toml` (40 reasons, hand-labelled supported / unsupported)
- Modify: `docs/eval.md` (the results)
- Test: `services/recommender/tests/test_eval_judge.py`

**Interfaces:**
- Produces: `judge_agreement(labels, verdicts) -> float` in `eval/metrics.py`.

- [ ] **Step 1: Write the failing test** (agreement of 3 of 4 labels is 0.75)
- [ ] **Step 2: Run it and see it fail**
- [ ] **Step 3: Implement `judge_agreement`** and the `judge` flag; the runner passes it to the graph settings.
- [ ] **Step 4: Run the eval tests** (`pytest tests/test_eval_*.py`). Expected: PASS.
- [ ] **Step 5: Commit**

**Ruling (cost):** the real eval run with the judge is a Bedrock run. It needs your approval before it starts, and its result goes in `docs/eval.md`.

## Improvement against cost (owner's requirement)

The judge ships only if the eval shows an improvement that is worth its cost. Run the same 23 scenarios with the judge off and on, and record in `docs/eval.md`:
- the improvement: the ungrounded-reason rate, and the string guard's false positives and misses, judged against the hand labels;
- the cost: the extra LLM call's tokens and dollars per session, and the added latency;
- the decision: ship, or leave the setting off. The result is written to `docs/decisions.md`.

This also covers the grounding false positives (plan line 138): the judge is expected to remove them, and the eval must show whether it does.

## Deferred and open

- The judge has no effect on `hit@2`, which scores dishes, not text. Its value shows only in the ungrounded-reason rate.
- Whether a third call per action is acceptable depends on the eval result above. If the judge ships, the budget rule in `docs/spec.md` must be amended in the same PR.
