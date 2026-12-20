# Ingredient Grouping for Lower Cost Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Shorten the agent prompt by showing ingredient groups (cumin, paprika → spices) and only the ingredients relevant to the request, and keep the cost saving only if the eval shows no loss in quality.

**Architecture:** A data file maps each ingredient to a group. `build_agent_prompt` shows, per dish, the group name in place of its ingredients, plus the individual ingredients whose names appear in the free text or the user's favorites. A setting (`PROMPT_INGREDIENT_GROUPS`, default off) selects the variant; prompt version `m3-v5` marks it in Langfuse. The eval compares the two variants on the same scenarios.

**Tech Stack:** Python 3.12, the existing prompt builder (`app/agent/prompts.py`), the existing eval (`eval/`).

**Spec:** none yet. Roadmap item from the M6 cost notes (`docs/eval.md`: about $0.0055–0.0060 per two-round session). **Ruling:** the saving is expected to be a few percent, because it shortens only the input; the output (reasons) costs about five times more per token. The plan is worth doing only if the eval confirms it.

## Global Constraints

- Ship only if the eval does not lose quality: hit share at most 2 points lower, and the ungrounded-reason rate not higher (**ruling**; it is my threshold, and you can change it before Task 3 runs).
- The prompt contains no exclusion data (`docs/spec.md` §5). Grouping must not add or reveal excluded dishes or ingredients.
- The vocabulary is closed (README rule 5); the ingredient names in the data file must all exist in `ingredients.json`.
- Tests never call Bedrock (README rule 10).

## Review Focus

1. The reason says "cumin" but the prompt only showed "spices". Expected: the string guard flags it (`ungrounded`) and the catalog reason is used. The eval must count this, not hide it.
2. A dish whose only ingredient is in a group with a hated ingredient. Expected: the dish is already filtered in code; the prompt never shows it.
3. An ingredient missing from the mapping. Expected: shown individually (the fallback), never dropped.
4. An empty group or a group with one member. Expected: the group is shown, nothing breaks.
5. The free text names "cumin" and the mapping groups cumin into spices. Expected: cumin is still shown individually, because the request names it.

## Tasks

### Task 1: Mapping data and its checks

**Files:**
- Create: `libs/common/src/dish_common/data/ingredient_groups.json`
- Modify: `libs/common/src/dish_common/vocabulary.py` (a loader `ingredient_group(name) -> str | None`)
- Test: `libs/common/tests/test_ingredient_groups.py`

**Interfaces:**
- Produces: `ingredient_group(name: str) -> str | None`; the JSON maps group name → list of ingredient names.

- [ ] **Step 1: Write the failing tests**

```python
def test_every_grouped_ingredient_is_in_the_vocabulary():
    for members in GROUPS.values():
        for name in members:
            assert name in INGREDIENT_NAMES

def test_cumin_is_in_spices():
    assert ingredient_group("cumin") == "spices"

def test_unknown_ingredient_has_no_group():
    assert ingredient_group("unobtainium") is None
```

- [ ] **Step 2: Run them and see them fail**
- [ ] **Step 3: Write the JSON (start from the 313 ingredient names; group only the obvious families: spices, herbs, dairy, nuts) and the loader**
- [ ] **Step 4: Run them and see them pass**
- [ ] **Step 5: Commit**

### Task 2: Prompt variant behind a setting

**Files:**
- Modify: `services/recommender/app/agent/prompts.py`, `services/recommender/app/settings.py` (`prompt_ingredient_groups: bool = False`)
- Test: `services/recommender/tests/test_prompts.py` (extend)

**Interfaces:**
- Consumes: `ingredient_group` from Task 1.
- Produces: `build_agent_prompt(..., ingredient_groups: bool = False)`; with it on, each candidate line shows `group:spices` and only the relevant individual ingredients; prompt version `m3-v5` when on.

- [ ] **Step 1: Write the failing tests**

```python
def test_grouped_prompt_is_shorter_than_default(candidates):
    assert len(grouped(candidates)) < len(default(candidates))

def test_request_named_ingredient_is_still_shown_individually():
    text = grouped(candidates, free_text="something with cumin")
    assert "cumin" in text

def test_default_prompt_is_unchanged():
    assert default(candidates) == DEFAULT_PROMPT_SNAPSHOT
```

- [ ] **Step 2: Run them and see them fail**
- [ ] **Step 3: Implement the variant**
- [ ] **Step 4: Run them and see them pass; run the whole recommender suite** (`uv run --env-file ../../.env pytest`) — the default prompt must be byte-identical.
- [ ] **Step 5: Commit**

### Task 3: Eval comparison (after Bedrock approval)

**Files:**
- Modify: `services/recommender/eval/runner.py` (a `prompt_ingredient_groups` flag)
- Modify: `docs/eval.md` (a new results section, both variants side by side)

- [ ] **Step 1:** Run the eval twice on the same scenarios, once per variant. **This calls Bedrock: it starts only after you approve the cost.**
- [ ] **Step 2:** Record hit share, ungrounded-reason rate, fallback rounds and cost per session for both variants in `docs/eval.md`.
- [ ] **Step 3:** Apply the ruling in Global Constraints. If the variant fails it, leave the setting off and record that as the decision (D-number in `docs/decisions.md`).
- [ ] **Step 4: Commit**

## Deferred and open

- The saving is measured on the eval's 23 scenarios only. Real menus with more ingredients per dish could save more; this is not measured.
