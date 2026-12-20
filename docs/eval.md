# Evaluation (M6)

How good the helper's suggestions are, measured on fixed scenarios. The harness is `services/recommender/eval/`; it runs on demand and never in CI (D62). Results below are from 2026-12-09, prompt `m3-v5`, weights `W_COSINE` 1.0, `W_PREFERRED` 0.5, `W_LONG_TERM` 0.3, `W_SESSION_TAGS` 0.5, `W_NOVELTY` 0.0, catalog snapshot `827d2cb1` (1,000 dishes).

## What is measured

23 scenarios in `services/recommender/eval/scenarios.toml`: 18 `tune` and 5 `holdout`. Each has a `must` rule (every shown dish must meet it) and a `hit` rule (what a good answer looks like), written over `all_of`, `none_of` and `any_of` tags. Scenarios cover diets, exclusions, free text, "like X" wishes, profile-only starts, learned tag weights and answered questions. Each scenario runs two rounds (2 dishes, then 3) in two modes: **agent** (the real LangGraph agent with Haiku 4.5) and **score-only** (the agent's pick call is withheld, so suggestions come in score order; free-text parsing still uses the model).

| Metric | Meaning |
|---|---|
| compliance | share of shown dishes that meet the `must` rule |
| hit@2 | the first two dishes of a round include one that meets the `hit` rule |
| hit share | share of all shown dishes that meet the `hit` rule (added because hit@2 and compliance sit at 100%) |
| diversity | distinct restaurants over dishes shown |
| ungrounded reasons | share of agent reasons that name a vocabulary fact or a price the dish's catalog data lacks |
| cost per session | Haiku 4.5 at $1 per million input and $5 per million output tokens, for one 2-round session |

## Results (final run)

| split | mode | compliance | hit@2 | hit share | diversity | ungrounded reasons (model) | fallback rounds | cost per session |
|---|---|---|---|---|---|---|---|---|
| tune (18) | score-only | 100% | 100% | 98% | 81% | n/a | 36 of 36 | $0.0006 |
| tune (18) | agent | 100% | 100% | 98% | 87% | 8% | 10 of 36 | $0.0055 |
| holdout (5) | score-only | 100% | 100% | 88% | 92% | n/a | 10 of 10 | $0.0011 |
| holdout (5) | agent | 100% | 100% | 92% | 92% | 20% | 2 of 10 | $0.0061 |

The agent rows are from the last full agent run (prompt `m3-v5`, 2026-12-09, after the grounding check was fixed in review); the score-only rows are from the earlier full run (prompt `m3-v4`). Both runs had Titan embeddings working, and the score-only path does not use the agent prompt, so the prompt version does not matter for those rows. Score-only rounds are all "fallback" by design (the pick call is withheld). A third run showed 97% compliance and 94% hit@2 for score-only on tune because one free-text parse call (`text-spicy-veg`) failed twice in a row and the round showed nothing; five reruns of that scenario passed, so it is treated as a transient Bedrock failure (the app fails safe: no dishes rather than dishes that ignore the diet).

"Ungrounded reasons (model)" is the share of the model's own reasons that state a vocabulary fact or a price the dish lacks; the guard replaces those with the catalog reason before the user sees them, so the share shown to users is about 0%. In the last run the model wrote 85 reasons and 9 were flagged (11%; the holdout rate of 20% is 4 of about 20 reasons). Reading them: 5 were real misstatements (cumin, breadcrumb, cheese twice, pastry; three of them words from the user's "like X" request) and 4 were false alarms (comparing to "Greek salad", "savory" on an umami dish, "smoky" for a smoked dish).

Reading the table: constraints are not broken, but compliance is a weak test. For scenarios with required or excluded tags, the search filter enforces them before ranking, so 100% is guaranteed by design; a scenario with no `must` rule counts as 100%; only the free-text scenarios really test whether the model's parse of the wish is right. The agent matches score order on hit@2 and is a little better on hit share and diversity in the holdout (5 scenarios, so treat it as a hint). The agent fell back to score order in 12 of 46 rounds (10 of 36 on tune, 2 of 10 on holdout, as in the table) (LLM errors, timeouts, or an "ask" with questions switched off in the eval), which is why its rows are not simply "the agent is better". Counting note: the 12 of 46 was counted before rounds were split by cause. It includes rounds with no eligible dish left (the agent was not called), which are now recorded as `exhausted`, and score-mode rounds are recorded as `withheld`, so a re-run may show fewer fallbacks. It costs about $0.0055 to $0.0060 per 2-round session; score order costs only the free-text parse.

## What the evaluation changed

| Finding | Change | Decision |
|---|---|---|
| Scoring weights: a 3 × 5 × 4 sweep on the tune scenarios without free text put the current set in the top tier; only `W_PREFERRED` = 0 hurt (hit share 47%) | weights unchanged | D59 |
| "like X" made 1 to 3 required tags (1 to 2 dishes left); "spicy" dropped `very_hot` dishes | intent prompt `m3-v3`: taste wishes are preferred tags | D60 |
| Cost: an agent call was about $0.0029 | compact candidate lines, prompt `m3-v4`: about −10% per call | D61 |
| About 6% of agent reasons (5 of 85, again 5 of 85 after the prompt change) stated a fact the dish lacks, mostly words copied from the user's request ("with cheese" on a dairy-free burger) | prompt `m3-v5` plus a runtime guard that drops a reason stating a vocabulary fact or a price the dish lacks | D63 |

## Known limits

- **Small sample.** 23 scenarios, 2 rounds each. A single reason or dish moves a percentage by several points; the holdout has 5 scenarios. Do not read differences of a few points as real.
- **The ungrounded check is a string check** against the dish's tags, name, restaurant name and description, plus the user's favorite dish names. It knows the tag vocabulary ("spicy" and "fiery" count as claims of a hot dish) and prices written as `₪45`, `45 ₪`, `45 shekels` or `45 NIS` (within one shekel; any matching figure in the reason is enough). It does not catch other claims or paraphrases ("very filling", "authentic"), and it skips the weight and price tags. A negated claim ("no meat", "meat-free") is not a claim. Comparisons to the user's request ("lighter than pad thai" when the user wrote it) are still flagged, so some good reasons are replaced by the plainer catalog reason. In the 85 reasons of the `m3-v4` run it flagged 11, of which 6 were false alarms; the first review of the branch found more (negations, restaurant names, favorites, price notations) and the check was fixed for those.
- **The shown ungrounded rate is about 0% by design, and the prompt line did not clearly lower the model's real misstatements.** On the `m3-v4` run 5 of 85 reasons were real misstatements; on the last `m3-v5` run 5 of 85 again. The flagged share is 11% against 13% before, but the two runs used different versions of the check, so they are not comparable. What keeps those reasons from users is the guard, within what the check can see; the prompt line alone is not shown to help.
- **Free-text scenarios parse their text separately in each mode**, so score-only and agent can start from different intents. This is noise, not bias.
- **Tuning and holdout are not fully separate.** One holdout "like X" row (cheeseburger) was printed while the intent prompt was being diagnosed (D60). Holdout "like X" is slightly optimistic.
- **Reasons are not graded for quality**, only for stated facts. An LLM judge was left out (cost, its own noise).
- **Cost target.** About $0.0026 per agent call and $0.0015 per free-text parse: a session of 3 to 4 actions is about $0.0095 to $0.0125 against the < $0.01 target. At the edge, not clearly met (D61). The owner declined shorter reasons and an ingredient cap.
- **Free-text embeddings** were blocked by an AWS permission (Titan `AccessDeniedException`) during the first runs and tuning of `m3-v3` and `m3-v4`. The final runs had them working, so "like X" ranking in the table above used embeddings; the earlier tuning numbers did not.
- **Langfuse cross-check** of one agent call per prompt version (2026-12-09, UTC): `m3-v3` at 09:04:06 to 09:04:13, `m3-v4` at 09:04:17 to 09:04:23. $0.002829 → $0.002524 per call, matching the harness's token-based estimate.

## Web checks (keyboard, contrast, demo flow)

Playwright (`web/e2e/`, run with `cd web && npm run e2e`) needs Postgres, Catalog, Profile and Recommender running; it starts the web app itself on port 3000 unless one is already there, and it resets the demo profile. On WSL, Chromium needed its system libraries once: `sudo npx playwright install-deps chromium`. The 7 tests pass (2026-12-09):

- **Demo flow:** empty profile → onboarding → "Skip for now" → dishes (an agent question is skipped if it comes first) → thumb up → free text → Order → confirmation page.
- **Keyboard:** Tab reaches Like, Dislike, Never show…, Order, Ask me a question and the free text box, in that order, in the desktop and the phone layout; Tab reaches Yes, No and Skip on an agent question; "Never show…" opens with Enter and Escape closes it and returns focus to its button; every stop reached has a visible focus ring (a global 2 px `:focus-visible` outline in `globals.css`). A self-check proves the ring detector reports a button whose outline was removed.
- **Not changed, for the owner to judge:** on onboarding, "Skip for now" comes after more than 40 tab stops, because each cuisine tile has a photo credit link and a select button. A keyboard user tabs through all of them first.

Contrast, computed from the colors in `web/app/globals.css` (WCAG 2.x ratios; text needs 4.5:1, component boundaries and states 3:1):

| Pair | Ratio | Result |
|---|---|---|
| ink on steam / surface / saffron / slip | 14.1 / 16.3 / 8.8 / 15.3 | pass |
| muted on steam / surface / slip | 4.8 / 5.5 / 5.2 | pass |
| basil on steam / surface | 5.6 / 6.4 | pass |
| chili on steam / surface; surface on chili | 5.2 / 6.0; 6.0 | pass |
| focus ring (ink) on steam | 14.1 | pass |
| free text box border, was `ink/20` on surface | 1.5 | **fail, fixed**: border is now `muted` (5.5 on surface, 4.8 on steam) |
| selected cuisine tile and ingredient chips, was a saffron ring on surface | 1.8 | **fail, fixed**: the ring is now `ink` (16.3) |

Left as they are: filled buttons (saffron, steam) whose own text label carries the contrast, and the active tab marker (bold ink text next to a muted inactive tab, plus `aria-current`).

## How to rerun

All commands run from `services/recommender`. Agent mode and free-text parsing call Bedrock (about $0.13 for the agent half of a full run, about $0.15 for both modes); score-only without free text calls nothing.

```bash
# 1. Save a catalog snapshot (Catalog must be running on its port)
uv run --env-file ../../.env python -m eval fetch --catalog-url http://localhost:8001 --out ../../data/raw/eval-snapshot.json

# 2. Check that every scenario parses and its tags are in the vocabulary (no model calls)
uv run python -m eval check --snapshot ../../data/raw/eval-snapshot.json

# 3. Run everything and write the records and a Markdown report
uv run --env-file ../../.env python -m eval run --snapshot ../../data/raw/eval-snapshot.json \
  --mode both --split all --out ../../data/raw/eval-run.json --report ../../data/raw/eval-run.md

# Re-score saved records after a metric change, with no model calls
uv run python -m eval report --snapshot ../../data/raw/eval-snapshot.json --records ../../data/raw/eval-run.json

# Weight sweep on tune scenarios without free text
uv run python -m eval sweep --snapshot ../../data/raw/eval-snapshot.json --grid W_PREFERRED=0.25,0.5,0.75 W_LONG_TERM=0.15,0.3
```

`--split tune` or `--only <id> ...` narrows a run; `--weights NAME=VALUE ...` overrides weights for one run. Choose weights and prompts on `tune`; look at `holdout` once at the end. The records and snapshot stay in `data/raw/` (not committed).
