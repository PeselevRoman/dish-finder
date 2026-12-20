# Ingredient Grouping for Lower Cost: Research Task

> **For agentic workers:** this is a research task, not an implementation plan. Its output is a short written recommendation with measured numbers. Do not change the agent prompt for it.

**Goal:** Decide whether grouping ingredients in the agent prompt (cumin and paprika shown as "spices") saves enough cost to be worth an eval run.

**Question to answer:** how many tokens does grouping save per session, and is that saving large enough to justify the eval comparison and the quality risk?

**Background:** a two-round session costs about $0.0055 to $0.0060 (`docs/eval.md`). The output (reasons) costs about five times more per token than the input, so a shorter input saves only a few percent overall.

## Research steps

- [ ] **Step 1: Measure the prompt size offline.** Build the agent prompt for the 23 eval scenarios with the current builder (`services/recommender/app/agent/prompts.py`) and with a grouped version that is not wired in. Compare character counts per prompt. **No Bedrock call** (no token counting API); convert characters to tokens with a stated ratio, and say which ratio.
- [ ] **Step 2: Estimate the saving.** Input tokens saved per session, times the input price, plus the output price for any change in reason length (assume no change at first). Give the result as a percentage of the session cost.
- [ ] **Step 3: Estimate the eval cost.** 23 scenarios, two variants, about $0.0058 per session: roughly $0.27 for the comparison. State it so the owner can approve it.
- [ ] **Step 4: Write the recommendation** in `docs/superpowers/research/2026-12-20-ingredient-grouping.md`: the measured sizes, the estimated saving, the eval cost, and a go or no-go.
- [ ] **Step 5: Owner decision.** If go, write the eval plan (the comparison and the ship rule in the earlier draft). If no-go, record it in `docs/decisions.md`.

## Output and done when

- The recommendation exists with measured character counts and a stated token ratio.
- The owner has decided go or no-go.
