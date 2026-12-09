# Cost savings in the agent prompt

We measured what one agent call costs in Langfuse, then shortened the dish list we send to the model. The prompt now prints each tag group once (`ingredient:dill,garlic`) and shows a dish's diet tags only when the user asked for that diet, since every candidate has already passed the filters. The same scenario, with the same catalog and the same input, got about **10% cheaper per agent call** (Haiku 4.5 on Bedrock), and a typical two-step session (2 dishes, then 3) went from **$0.0058 to $0.0053**. The answers stayed correct in the check: compliance and hit@2 were 100% before and after, and latency stayed about the same (1.3 to 1.8 s per call, under the 2.5 s limit).

| Interaction (one agent call) | Before (`m3-v3`) | After (`m3-v4`) | Change |
|---|---|---|---|
| First suggestions (2 dishes) | $0.002829, 1.79 s | $0.002524, 1.74 s | −10.8% |
| Next suggestions (3 dishes) | $0.003016, 1.34 s | $0.002745, 1.53 s | −9.0% |
| Two-step session (sum of both calls) | $0.005845 | $0.005269 | −9.9% |
| Input tokens, both calls | 4,305 | 3,644 | −15% |

Source: Langfuse traces, one agent call per cell, run on 2026-12-09. The token counts come from the eval harness for the same two runs.

**Limits to say out loud.** This is one scenario, one trace per cell, not an average over many sessions. The text got 30% shorter but the tokens only 15%, and output tokens cost five times more than input tokens, so the saving is about 10%. At about $0.0026 per call, a session of 3 to 4 actions costs about $0.008 to $0.011 for the agent calls, so the target of under $0.01 per session is met for short sessions and at the edge for long ones.
