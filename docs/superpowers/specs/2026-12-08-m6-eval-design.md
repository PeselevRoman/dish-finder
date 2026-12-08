# M6 Evaluation and hardening: design

Status: draft for approval, 2026-12-08. Branch `feat/m6-eval`. Scope comes from `docs/plan.md` (M6), `docs/spec.md` (AI evaluation row), D38, D55 and D58.

## Intent and why

The owner wants evidence that the demo recommends well, not only that it runs: numbers to show in the course presentation and to defend, and a way to tune the prompt (`m3-v2`) and the scoring weights (`search.py`) on results instead of by feel. The cost per session (< $0.01) and the open "like X" prompt question (D55) can only be judged on the same scenarios, so the eval harness comes first and the rest builds on it. Priority: eval and its write-up first; web checks and E2E last, and cut first if M6 is cut.

## Goals

- ~20 fixed scenarios with acceptance criteria, run in two modes: agent and score-only.
- Four metrics per mode: constraint compliance, hit@2, restaurant diversity, ungrounded-reason rate.
- Tuning of prompt and weights from the results; the changes and before/after numbers recorded in the PR and in `docs/eval.md`.
- "Like X" check: 3 to 4 scenarios that measure how many required tags `m3-v2` produces from a loose wish and how many dishes survive.
- Cost per session measured in Langfuse, with levers applied only if judged on the scenarios.
- A local E2E smoke test of the full flow.
- Web checks M5 did not cover: keyboard focus, contrast, one Playwright run of the demo flow.

**Done when** (from the plan): eval results are in `docs/eval.md` and the local E2E smoke passes.

## Non-goals

- No eval in CI. CI never calls Bedrock or Langfuse (spec); the harness is on demand only.
- No LLM judge for reasons (see Decisions).
- No new product features, no deploy work (M7). The smoke test is rerun on the deployed app in M7, not built for it here.
- No 10k-dish benchmark (exists, `test_benchmark.py`).

## Anti-goals

- Metrics that look good because criteria are weak or because the weights were fit to the reported scenarios.
- An eval that needs all three services and the web app running for every tuning round.

## Constraints

- Local first (D38): one machine, local PostgreSQL, Bedrock calls from the dev machine allowed, no Docker.
- Never read or print `.env`; pass it only as `--env-file`. Nothing starts a server, build or install without the owner's confirmation. This includes the local database, the three services, the web app and the Playwright browser download.
- `docs/presentations/` is not touched or linked.
- Real Bedrock spend must stay small: about 20 agent runs per round at roughly $0.003 each, plus parse calls for free-text scenarios.

## Approaches considered

- **A. In-process harness.** Script calls `search()` and the agent graph directly. Cheap reruns, deterministic score-only mode. Skips HTTP, Profile and the web app.
- **B. HTTP client against running services.** Tests the real path but needs all services up, is slower and noisier, and score-only mode needs a debug switch.
- **C. A for metrics plus a separate E2E smoke test (chosen by the owner).** The eval stays cheap to rerun while tuning; the smoke test covers the real path once, separately, and is reused in M7.

## Design

### 1. Eval harness (`services/recommender/eval/`)

- **Scenarios** in one YAML file. Each has: id, name, a profile (favorite dishes or cuisines, long-term weights if relevant), optional free text and optional answers, a `split` of `tune` or `holdout`, and acceptance criteria as tag rules: `must` (tags every shown dish needs), `must_not`, and `hit` (what at least one of the top 2 must satisfy, for hit@2). Example: "vegetarian, spicy, not Italian".
- **Mix:** about 15 `tune` and 5 `holdout`; 3 to 4 are free-text "like X" requests (for example "something like shnitzel") and a few are cold start or profile-only.
- **Runs:** per scenario, score-only takes the top results of `search()` in score order; agent mode runs the real graph with Haiku 4.5 on Bedrock and the real embedder, through the existing tracer so each run lands in Langfuse. Both modes start from the same context and candidate shortlist.
- **Metrics**
  - Compliance: share of shown dishes meeting `must` and `must_not`.
  - hit@2: 1 if at least one of the top 2 dishes meets the `hit` rule.
  - Diversity: distinct restaurants among the shown dishes divided by dishes shown.
  - Ungrounded-reason rate: share of agent reasons that mention a dish fact (tag, ingredient, cuisine, price) not present in that dish's catalog data. Computed by string matching against the dish record. Score-only has no LLM reason, so the metric is agent-only.
  - For "like X" scenarios also: required tags produced, and dishes matching them (the D55 signal).
- **Output:** a JSON file per run (git-ignored under `data/`) and `docs/eval.md` with a table per mode and split, the weights and prompt version used, and the date. The `holdout` rows are reported separately and are not used to choose weights or prompt edits.
- **Needs:** the seeded local catalog and the Recommender's environment. The harness is run by the owner's go-ahead.

### 2. Tuning

- Weights: grid or hand sweep over `W_PREFERRED`, `W_LONG_TERM`, `W_SESSION_TAGS` on the tune split, score-only mode (free and deterministic). Pick the best that does not lower compliance.
- Prompt: edits (a new version, `m3-v3` or later) judged on the tune split in agent mode, including "like X" handling and the weak price-question opener noted in the plan. D55 chose a warning; the prompt may change only if the data shows loose wishes become too many required tags.
- Each change and its before/after numbers go in the PR description and `docs/eval.md`; any behavior change is recorded as a decision in `docs/decisions.md`.
- Final numbers are one run on both splits with the chosen settings.

### 3. Cost per session

From Langfuse traces of the eval runs plus a short scripted session of 3 to 4 actions. Compare with the < $0.01 target. If over, apply the plan's levers (shorter candidate lines, shorter feedback section; prompt caching only if the static part is large enough) and judge each on the tune split before keeping it.

### 4. E2E smoke test (separate from the harness)

A script that drives the real API over HTTP: onboarding with a profile, helper suggestions, a thumb, free text, an order, and the new session after it; plus skip and reset paths from D58. It checks that each step succeeds and responses are well formed, not recommendation quality. It takes the base URLs as arguments so M7 can rerun it on the deployed app. Needs Catalog, Profile and Recommender running locally, started only on the owner's confirmation.

### 5. Web checks (last)

- Keyboard focus: tab order and visible focus through onboarding, helper, thumbs and the question skip, in both layouts. Fixes are small and made on the spot.
- Contrast: check text and chip colors against WCAG AA; fix failures.
- Playwright: one run of the demo flow in a browser. Needs the web app running and a browser download, both on the owner's confirmation.

## Order of work

1. Scenarios and harness, score-only mode first (no model calls), then agent mode.
2. Baseline run on both splits.
3. Weight sweep, prompt iterations, cost check and trims.
4. Final run, `docs/eval.md`, decisions.
5. E2E smoke test.
6. Web checks.
7. Mark M6 done in `docs/plan.md` on the same branch before the PR.

## Left to the builder

File layout under `eval/`, YAML schema details, how the string check tokenizes reasons, the sweep grid, and the smoke test's runner (plain script or pytest marked as non-CI), as long as it stays out of CI.

## Open points

- Whether holdout results are shown in the presentation alongside tune results or only mentioned as a check. Default: report both, labeled.
- If Playwright cannot be installed on this WSL machine, fall back to a manual checklist and say so in `docs/eval.md`.
