# Cost savings in the agent prompt

We measured what one agent call costs in Langfuse, then shortened the dish list we send to the model. The prompt now prints each tag group once (`ingredient:dill,garlic`) and shows a dish's diet tags only when the user asked for that diet, since every candidate has already passed the filters. The same scenario, with the same catalog and the same input, got about **10% cheaper per agent call** (Haiku 4.5 on Bedrock), and a typical two-step session (2 dishes, then 3) went from **$0.0058 to $0.0053**. The answers stayed correct in the check: compliance and hit@2 were 100% before and after, and latency stayed about the same (1.3 to 1.8 s per call, under the 2.5 s limit).

| Interaction (one agent call) | Before (`m3-v3`) | After (`m3-v4`) | Change |
|---|---|---|---|
| First suggestions (2 dishes) | $0.002829, 1.79 s | $0.002524, 1.74 s | −10.8% |
| Next suggestions (3 dishes) | $0.003016, 1.34 s | $0.002745, 1.53 s | −9.0% |
| Two-step session (sum of both calls) | $0.005845 | $0.005269 | −9.9% |
| Input tokens, both calls | 4,305 | 3,644 | −15% |

Source: Langfuse traces, one agent call per cell, run on 2026-12-09. The token counts come from the eval harness for the same two runs.

**Limits to say out loud.** This is one scenario, one trace per cell, not an average over many sessions. The text got 30% shorter but the tokens only 15%, and output tokens cost five times more than input tokens, so the saving is about 10%.

# An evaluation finding we caught and fixed: invented facts in reasons

The final evaluation also checks every reason the model writes against the dish's catalog data. It found that about **6% of reasons (5 of 85) stated a fact the dish does not have**: for example "with cheese" on a dairy-free shrimp burger, or "with lime" on fried bananas. The cause was visible in the examples: the model copied a word from the user's request ("like a cheeseburger") into the reason. The dishes themselves were always correct, because the diet and ingredient filters work on the catalog tags (compliance stayed at 100%); only the explanation sentence was wrong.

We fixed it in two ways. First, a better prompt (`m3-v5`) tells the model to describe only what the shortlist lists for that dish and not to copy ingredients or dish names from the user's wishes. Second, a guard in the agent checks each reason against the dish's data before it is shown, and replaces a reason that states a missing fact with the plain catalog-built reason. The prompt line adds about 1% to the cost of a call.

**Limits to say out loud.** The check found 11 flagged reasons, 6 of them false alarms (for example "lighter than pad thai" compares to the user's request), so the guard sometimes swaps a fine reason for the plainer one. After the fix we ran the same 23 scenarios again: the agent still scored **100% compliance and 100% hit@2** on both the tune and holdout sets, no reason shown to the user stated a missing fact (**0%**, down from 6%), and the cost per session stayed at $0.0055 to $0.0060. The guard replaced 7 of 83 reasons (8%) with the plain one, against 11 of 85 (13%) flagged before the prompt change. That drop is small and from one run, so we do not claim the prompt line alone fixes it; the guard is what guarantees it.
