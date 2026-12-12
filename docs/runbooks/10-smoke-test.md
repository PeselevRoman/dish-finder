# 10 Smoke test on the live site

## What
Run the scripted end-to-end check against `https://dishfinder.oz-ai.click`.

## Why
It exercises the whole flow through the real stack (ALB, proxy, three services, RDS, Bedrock): onboarding data, suggestions, thumbs, a question, free text, Never show, a mock order and the learned preferences. 30 or 31 steps (one extra step, "skip the agent's question", runs only when the agent asks a question on its own); each prints `ok` or `FAIL` with the reason. Run it after the first deploy, after every wake from parking (runbook 11) and when you want to be sure before a demo.

## Steps
From the repository root on your machine (ask Claude before it runs anything for you):
```
uv run --project services/recommender python scripts/e2e_smoke.py \
  --recommender https://dishfinder.oz-ai.click/api/recommender \
  --profile https://dishfinder.oz-ai.click/api/profile \
  --yes-reset --wait 300
```
- `--yes-reset` is required because the run **resets the demo profile** (favorites, bans, orders). Do not run it while someone is using the demo.
- `--wait 300` waits up to 5 minutes for both services to answer `/health` first (useful right after a wake).

## Check
The last line says `N of N steps passed` (30 of 30 or 31 of 31, see above) and the exit code is 0. On a failure the output lists the failed steps. Typical causes: a service still starting (rerun with `--wait`), the database stopped (runbook 11), Bedrock access missing on the instance role (runbook 03), or the agent legitimately having nothing to ask (rerun; a known limit, listed in `docs/plan.md`).

## Cost
About $0.02 of Bedrock per run.

## Undo
Nothing to undo; the demo profile is left empty after the reset step and then filled by the flow. Use Settings → Reset demo profile in the app for a clean slate.
