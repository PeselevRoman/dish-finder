# Build plan

One milestone = one feature branch = one PR into `main`. Merge only when CI is green. Part 2 is due **12-12**.

**Local first (D38):** M0–M6 run entirely on one machine: services and the web app started directly, local PostgreSQL, no Docker and no deployment infrastructure. Bedrock API calls from your machine are allowed (D38, amended). Deployment is its own milestone (M7) after the core flow works locally. The old per-milestone dates assumed deploy-first; they need re-planning, so none are shown here.

**Status:** ⬜ not started · 🟨 in progress · ✅ merged

## M0: Local skeleton 🟨
Branch: `feat/m0-skeleton`
- [x] Settle the open decisions in `docs/decisions.md` (D33–D36)
- [x] Repo layout from `CLAUDE.md`; each service is a FastAPI app with `GET /health`
- [x] Shared conventions: RFC 9457 error handler, settings from env vars, structured logging (`libs/common`)
- [x] Web proxy: `/api/<service>/…` allow-listed route handler and `/healthz` (D37)
- [x] `ci.yml`: ruff + pytest per Python project, web typecheck and build (not yet run on GitHub)
- [x] `infra/docker-compose.yml` written for M7 (not used locally, never run: no Docker here)
- [x] Local run instructions in the README: how to start each service and the web app with the right env vars
- [x] Local PostgreSQL: create the database and the three schemas from `infra/postgres/init.sql`

**Done when:** the three services and the web app run together on your machine, and `/api/{catalog,profile,recommender}/health` returns OK through the web proxy.

## M1: Catalog, Profile and seed data 🟨
Branch: `feat/m1-catalog-profile`

Status: built, reviewed, and run for real on the local database (2026-12-02): `alembic upgrade head` applied to `catalog` and `profile`; the seed loaded 50 restaurants, 1,000 dishes and 15,989 tags with Claude enrichment (0 fallbacks, 10.8% `other`) and 1,000 Titan V2 vectors (1024 dimensions). Not yet checked against the running Catalog API (`/snapshot`).

Finish wave (D45-D48), run for real on the local database (2026-12-04): migration `0002` applied to `catalog`, then the reseed with the cleaned vocabulary (313 names; 295 in use, no vague names), the pinned dataset and Unsplash photos. Result: 50 restaurants, 1,000 dishes, 15,803 tags, 1,000 Titan V2 vectors (1024 dimensions), 10.0% `other`, desserts carry no weight, 4.53 ingredient tags per dish. Photos: 18 of 19 dish types, 995 dishes (18 distinct photos, each with credit text and a profile link). Two graceful degradations: one Claude batch (10 dishes) returned an unparseable answer and fell back to the keyword rules, and the `pizza` search returned no usable photo, so the 5 pizza dishes had none. The `pizza` pin (D49, photo `RqciGS0ypi0`) was then applied for real with `python -m app.seed.apply_photos` (2026-12-04): all 1,000 dishes now have a complete photo (19 distinct photos); the 5 pizza dishes share the pinned photo, credited to its photographer with a profile link. The first run's numbers above are history.

- [x] Catalog schema + Alembic: `restaurant`, `dish` (embedding, embedding_model, photo_url, photo_credit, photo_credit_url, published), `dish_tag`
- [x] Tag vocabulary as Pydantic enums (spec §5), shared by the seed script and the Recommender
- [x] `EmbeddingProvider` interface with Amazon Titan Text Embeddings V2 on Bedrock as the default: 1024 dimensions, normalized, model ID stored with each vector (D34; D39 superseded)
- [x] Catalog API: list/get dishes, published snapshot endpoint (dishes + tags + embeddings)
- [x] Profile schema + API: `demo_user`, `hard_pref`, `preferable`, `order`; reset endpoint
- [x] Seed (`python -m app.seed` in the Catalog service): MenuVision → ~1,000 dishes / 50 restaurants → ILS prices → vocabulary mapping → Claude on Bedrock (keyword-rule fallback) fills temperature/weight/dish_type → embeddings
- [x] Unsplash photo, one per dish type (D47): built, tested and run for real: 19 of 19 dish types, all 1,000 dishes (the `pizza` search found nothing usable, so `pizza` is pinned to a hand-picked photo, D49). Without a key, or for a dish without a photo, `photo_url`, `photo_credit` and `photo_credit_url` stay NULL and M5 shows a placeholder
- [ ] Follow-ups (small): log the Claude `stopReason` / raise `maxTokens` if batches keep falling back; the open minors listed in the review ledger
- [x] API tests for both services (test DB), on throwaway schemas, with the seed's Bedrock calls stubbed (D43)

**Done when:** the seed runs end to end locally (needs Bedrock access), the Catalog snapshot returns ~1,000 tagged, embedded dishes (photos optional until the reseed with an Unsplash key), and Profile CRUD works.

## M2: Recommender core: search, validate, fallback 🟨
Branch: `feat/m2-recommender-core`

Status: built, reviewed, and run for real on the local database (2026-12-05): the Recommender migration `0001` was applied to the `recommender` schema, and Catalog, Profile and Recommender were hand-tested together through the web proxy. The cold first call (catalog load included) took 1.0 s through the proxy (limit 3 s); `/snapshot` takes 0.8 s for 13 MB; later calls take about 40 to 55 ms. Checked by hand: sets of 2 then 3, no repeated dish, a session tag filter (`cuisine:ethiopian`), a Profile ban applying on the very next call (restaurant, dish and hated ingredient), a favorite shaping the ranking, and the error cases (422 VALIDATION, 404 NOT_FOUND). The Profile was restored to empty afterwards. Tests use throwaway schemas and fakes for Catalog and Profile. The benchmark (10,000 dishes x 1024 dimensions, 733 eligible) has a median of 3.1 ms for retrieval and scoring (limit 100 ms). The hypothesis property test passes. Known: a favorite can be suggested back to the user (the spec does not exclude favorites).

- [x] **First:** property test (`hypothesis`). For random catalogs and exclusions, with a mocked LLM returning banned / unknown / duplicate / non-shortlist IDs, no result ever violates the constraints
- [x] NumPy index loaded from the Catalog snapshot, with periodic refresh
- [x] `search_dishes`: filter (exclusions, session tags, already shown) → score (cosine + tags + long-term prefs + novelty) → shortlist of 10: the best dish of each restaurant first, then the next-best dishes
- [x] Output validator (unique shortlist IDs, re-check exclusions, one per restaurant, relaxed only to reach the minimum set size of 2 then 3) + score-order fallback
- [x] Sessions + `session_event` in the Recommender schema
- [x] `UNAVAILABLE` when Profile or Catalog can't be reached
- [x] Benchmark: < 100 ms on 10k dishes, without the LLM (median 3.1 ms)
- [x] Langfuse client wired in (no-op in tests): the tracer interface with a no-op default came in M2; the real Langfuse SDK came in M3 (real SDK in code; not yet verified against a real Langfuse)

**Done when:** `POST /sessions` and `POST /sessions/{id}/suggestions` return valid dishes with no LLM at all (fallback path), and the property test passes.

## M3: LangGraph agent, questions and free text 🟨
Branch: `feat/m3-agent`

Built, reviewed and tested with a fake LLM, fake embedder and fake tracer (CI never calls Bedrock or Langfuse), then run for real on the local machine on 2026-12-05 (Haiku 4.5 on Bedrock, Titan V2 embeddings, Langfuse cloud). The first real run found two problems, both fixed and rerun: Haiku wrote tags with a space after the colon (`temperature: hot_dish`), which the strict parser rejected, so free text always asked to rephrase (the parser now normalizes the model's tags only, prompt `m3-v2`); and the cold-start question was an ingredient (`Would you like parsley in it?`), so ingredient questions now come only when no other group splits the candidates. Open for M6: price questions (`Something mid?`) are a weak opener, and the cost per session is at the edge of the target (see M6).
- [x] Graph: `get_context` → (free text? `parse_intent`) → `search_dishes` → agent (recommend or ask) → validate / `best_question` → respond
- [x] Agent prompt: 10 candidates + session intent, feedback and taste summary; structured JSON output; reasons cite only supplied fields; no global claims; no exclusion data (prompt version `m3-v2`)
- [x] `best_question`: tag closest to a 50/50 split, fixed templates; user can request a question directly (no LLM call); agent questions capped at 3 per session
- [x] Free text: parse into required/excluded/preferred tags (validated) + embed and blend into the want vector (only when model id and dimensions match the catalog); unmappable, a parse failure or no LLM → `kind: "rephrase"`
- [x] Yes/no answers: `POST /sessions/{id}/answers` records ±1.0 in a session tag-weight map (migration `0002`, shared with M4 thumbs), soft score effect only, and returns the next set. Migration `0002` is written and tested on a throwaway schema; applied to the real `recommender` schema on 2026-12-05 (revision 0002, five new columns, no sessions existed)
- [x] 2.5 s timeout per LLM call, no retries; LLM failure on the agent step gives the score-order set with `source: "fallback"`
- [x] Langfuse tracing code: real SDK when the keys are set, no-op otherwise, prompt version and token usage on each generation (traces from the hand test arrived in Langfuse: model, version `m3-v1`, input and output, token usage and a cost of about $0.003 per agent call)
- [x] Web proxy: 10 s timeout for the Recommender only (free text makes two LLM calls)
- [x] Latency probe script: `python -m app.agent.probe [--n 5]` (tested with a fake LLM; run against Bedrock once by hand, see the probe result below)
- [x] Graph-routing tests with a fake LLM; fallback tests (timeout, bad JSON, bad IDs)
- [x] Haiku latency probe against the 2.5 s limit (by hand, 2026-12-05, `us.anthropic.claude-haiku-4-5-20251001-v1:0`, prompt `m3-v1`, 5 calls, 0 errors): p50 1.10 s, max 1.72 s (first call), limit 2.5 s: PASS. About 1,246 input and 106 to 141 output tokens per agent call
- [x] Apply migration `0002` to the real `recommender` schema (by hand; done 2026-12-05, verified with `alembic current` and the column list)
- [x] End-to-end hand test with the real LLM through the web proxy (2026-12-05): cold start asks a question (0.8 s); `ask: true` answers in 0.05 s with no LLM call; yes and no answers shift the next sets (mid-price, heavy); recommend sets of 2 then 3 come back in about 1.6 s with LLM reasons grounded in the dish fields, `source: agent`, no repeated dish; the 3-question cap falls back to score order; gibberish free text gives `rephrase`; a repeated answer gives 400; free text "something warm and not heavy" (after the parser fix) returns only hot, light dishes in 3.8 s (parse, embed and agent, limit 10 s). Traces were checked in Langfuse by the user. Test sessions were deleted afterwards

**Done when:** the helper works end to end through the API on your machine with the real LLM, and CI passes with the LLM mocked.

## M4: Feedback, Never show and orders ✅
Branch: `feat/m4-feedback-orders`
- [x] Thumbs: Rocchio update (`want_vec ± α/β·dish_vec`, normalize) + tag weights; session only
- [x] Never show: optional after 👎; persists a restaurant/dish ban or hated ingredient in Profile; applies on the next request
- [x] Mock order through the Recommender: check the dish was shown and is eligible → Catalog canonical data → Profile saves the order and updates preferences in one transaction
- [x] No dish repeated within a session; "no candidates left" message with an option to relax preferences

Covered by tests with fake Profile and Catalog (`services/recommender/tests/test_loop.py`, NFR1 property in `test_agent_property.py`); no hand test against the real database has been done yet.

**Done when:** the full loop (suggest → feedback → new suggestions → order → preferences changed) passes an integration test.

## M5: UI ✅
Branch: `feat/m5-ui` (merged in PR #9, together with M5b)

Status: built and covered by unit tests of the client logic (`web/lib/`); components are not unit-tested; Playwright was added in M6 (`web/e2e/`, see `docs/eval.md`). Decisions and known gaps are in D53 and D58. The API-level hand test passed on 2026-12-07 (see below) and the owner clicked through the app in a browser on 2026-12-08, during and after M5b.
- [x] Screens: onboarding, settings, helper (cards with photo, name, restaurant, price, reason), dish details, mock order confirmation
- [x] 👍/👎 with the optional "Never show" menu, question card, free-text box, "ask me a question" button
- [x] Photo credit under each photo: the text from `photo_credit` ("Photo by {name} on Unsplash") linked to `photo_credit_url` (the photographer's profile with `utm_source=dish_finder&utm_medium=referral`), shown with "Illustrative photo"; a dish without a photo shows a placeholder (spec NFR8, D47)
- [x] Clear `UNAVAILABLE` and "no candidates" states
- [x] Tech view (`?tech=1`, D56; first a header toggle), reasoning slip and session strip, fed by the new read-only `GET /sessions/{id}/debug` (D53)
- [x] API-level hand test through the web proxy (2026-12-07, real Postgres, real Bedrock, services and `npm run dev` started by hand, a script doing what the UI does; 33 of 34 checks passed and the one failure was a wrong expectation in the script: after an answer the agent legitimately asked a second question). Passed: all five pages return 200; the catalog grid input (200 dishes, 18 dish types, all with https photo credits); favorites and onboarding bans saved (a duplicate ban gives 409); first set 2 dishes with reason and score; `GET /sessions/{id}/debug` shape; 👎 gives 3 new dishes, creates no ban and changes the tag weights (strip chips); Never show an ingredient saved with source `feedback` and none of the next dishes contain it; an unknown ingredient is rejected; "ask me a question" and its pending tag in debug; free text in 3.9 s (limit 10 s); gibberish gives `rephrase`; an order of a shown dish gives 201 and an unshown dish gives 400 with detail; learned tag and restaurant weights appear and restaurant names resolve; relax keeps bans; an unknown session gives 404 and a malformed id 422; with Profile stopped feedback, suggestions, orders and the Profile proxy return 503 `UNAVAILABLE` and no session event is written; after Profile restarts everything works; Profile reset empties the profile. Test data was deleted afterwards. NOT verified: how the screens look and behave in a browser (layout at 390 px, reasoning slip, keyboard focus, contrast, "going back to the helper keeps the shown set", Dismiss-only banners, the new-session notice, photo credit links in the page)
- [x] Browser click-through (2026-12-08, by the owner, on the M5b build): onboarding, helper in both layouts, 👍/👎, "Ask me a question", free text, order and the new session after it, Settings, Reset. It led to the fixes in D55–D58. Not covered: keyboard focus and contrast checks, and a Playwright run (M6)

**Done when:** the demo flow works by clicking through the app on `localhost`.

## M5b: Desktop layout, cuisine onboarding, thumb learning ✅
Branch: `feat/m5-ui` (merged in PR #9)

Status: built, covered by unit and API tests, hand tested in a browser by the owner (2026-12-08). Design: `docs/superpowers/specs/2026-12-08-m5b-desktop-cuisines-thumbs-design.md`. Decisions and known gaps are in D54.
- [x] Profile: `POST /profile/nudges` (steps 0.06 / 0.04 / 0.02, clamp ±2) and favorite cuisines (`PUT /profile/favorite-cuisines`)
- [x] Recommender: symmetric long-term squash (`W_LONG_TERM = 0.3`), thumbs nudge long-term weights with the `learning` field on feedback responses, want vector from favorite cuisines
- [x] Catalog: `cuisine_photo` table (migration 0003), `GET /cuisines`, seed step `apply_cuisine_photos`
- [x] Web: cuisine api and tiles, onboarding picks cuisines, Settings shows favorite cuisines and signed learned weights, layout flag (`?phone=1`, D57; first a header toggle), desktop layout with cards in a row (phone layout kept)
- [x] Hand test (2026-12-08): migration 0003 applied; the cuisine photo seed run for real; API-level script 16/16; browser click-through by the owner. Later photo work: all 20 cuisines and 19 dish types now use hand-picked pinned Unsplash photos (`PINNED_CUISINE_PHOTOS`, `PINNED_PHOTOS`), seeded for real
- [x] Fixes found by testing (D55–D58): a "few matches" warning with Relax, an order ends the session, embedding failure logging, "Show me other dishes", skip for onboarding and agent-asked questions, `?tech=1` and `?phone=1` instead of header toggles, learned weights sorted and shown only in tech view, prices shown in shekels, the "New" badge removed, a tiny-vector fix in `rocchio`

**Done when:** the hand test passes in a browser. Done.

## M6: Evaluation and hardening ✅
Branch: `feat/m6-eval` (merged in PR #11)

Status: done and merged (built 2026-12-09). Results, limits and the rerun commands: `docs/eval.md`. Decisions D59 to D63. Design and plan: `docs/superpowers/specs/2026-12-08-m6-eval-design.md`, `docs/superpowers/plans/2026-12-08-m6-eval.md`.
- [x] ~20 eval scenarios with acceptance criteria; metrics: compliance, hit@2, diversity, ungrounded-reason rate; agent vs score-only
- [x] Tune prompt and scoring weights from the results; record them in the PR (weights unchanged D59; prompts `m3-v3` D60, `m3-v4` D61, `m3-v5` D63; results in `docs/eval.md`)
- [x] Free-text "like X" requests: check on the eval scenarios whether the intent prompt (`m3-v2`) makes loose wishes into too many required tags (D55 only warns the user; the prompt is unchanged). Done: `m3-v3` makes them preferred tags (D60)
- [x] Web checks that M5 did not cover: keyboard focus, contrast and a Playwright run of the demo flow (M5 notes) (2026-12-09: 7 Playwright tests pass, two contrast failures fixed; results in `docs/eval.md`)
- [x] E2E smoke test of the full flow, run locally (2026-12-09: `scripts/e2e_smoke.py`, 31 of 31 steps passed; re-run on the deployed app in M7)
- [x] Check the cost per session in Langfuse (< $0.01 target; checked on 2026-12-09: about $0.0026 per agent call, a 3 to 4 action session is at the edge, not clearly met, D61). Known risk from the M3 hand test (2026-12-05, prompt `m3-v1`, Haiku 4.5): an agent call is about 2,100 input and 170 output tokens, about $0.003 (Langfuse prices the model correctly); a free-text action adds a parse call of about $0.0015; a session of 3 to 4 actions is therefore about $0.009 to $0.012, at or just over the target. M4 adds feedback to the prompt, so it will grow. Levers: shorter candidate lines (descriptions, tags), a shorter feedback section, prompt caching only if the static part is large enough. Judge any trim on the eval scenarios, not by guess. If M6 is cut, do a quick candidate-line trim in M5 so the target is not left unchecked

**Done when:** eval results are in the repo (`docs/eval.md`) and the local E2E smoke passes.

Deferred minors (found in the M6 reviews, not fixed; see the rule in `CLAUDE.md`):
- [x] `web/e2e/keyboard.spec.ts`: the focus-ring detector counts any non-`none` `box-shadow` as a ring, so a Tailwind `ring-*` class (including `ring-transparent`) can hide a removed outline. Compare the shadow before and after focus instead
- [x] `web/e2e/keyboard.spec.ts`: the two layout tests sit inside a `for` loop without indentation (no formatter is configured for the web code)
- [x] `scripts/e2e_smoke.py`: the "ask me a question" step fails when the agent legitimately has nothing to ask (`NOTHING_TO_ASK_MESSAGE`); accept a suggestions answer with a message
- [x] `scripts/e2e_smoke.py`: an unexpected response shape (`KeyError` on `kind` or `learning`) escapes `main` as a traceback with no summary; catch `Exception` next to `Abort` (done in M7)
- [x] `scripts/e2e_smoke.py` and `web/e2e/helpers.ts`: both reset the demo profile at whatever URL they are given. Add a `--yes-reset` flag or a warning for a non-localhost URL before the M7 run against the deployed app. Done in M7 for the script (`--yes-reset`); `web/e2e/helpers.ts` is hard-coded to `127.0.0.1`, so it needs nothing
- [x] `eval/scenarios.py`: `hated_ingredients`, `favorite_cuisines` and `tag_weights` are not validated (a typo silently turns a constraint into a no-op), and `favorite_dish_ids` is not checked against the snapshot
- [x] `eval/report.py`: in score mode every round counts as a fallback (the pick call is withheld), so a real parse failure there does not stand out; count only fallbacks with another cause
- [x] `app/agent/graph.py`: a reason dropped by the grounding guard (D63) is not logged or traced; add a count so the share replaced can be watched in production (M7). Done in M7: an INFO log line `grounding guard replaced N of M reasons`; no trace field
- [x] Onboarding: "Skip for now" comes after more than 40 tab stops (each cuisine tile has a photo credit link and a select button); consider moving the skip link up (owner's call, see `docs/eval.md`) Done: the skip link is now under the heading on the cuisine step; the keyboard test checks it is reached within three stops.
- [ ] Grounding check (D63): comparisons to the user's request ("lighter than pad thai") and wording such as "smoky" for "smoked" are still flagged, so some good reasons become the plain catalog reason


## M7: Deploy to AWS 🟨
Branch: `feat/m7-deploy`
Only after M0–M6 work locally. Everything AWS lives here (D38).

Status (2026-12-12): the repo side is built and tested: code changes, `deploy.sh` with stub tests, compose files and 13 owner runbooks in `docs/runbooks/`. The AWS side was done by the owner by hand, following the runbooks. The site is live at `https://dishfinder.oz-ai.click` (ALB, ACM, EC2 on Ubuntu 24.04, RDS), the smoke test passes on it (30 of 30) and a manual CD run (`workflow_dispatch`) is green. CD also runs green from a merge to `main`. Still open: one park and wake (after the demo). Design: `docs/superpowers/specs/2026-12-10-m7-deploy-design.md`; plan: `docs/superpowers/plans/2026-12-10-m7-deploy.md`; decisions: D64. Host name `dishfinder.oz-ai.click`, region `us-east-1`.
- [x] Runbooks 00 to 12 for every AWS and GitHub step, including park and wake, and tear-down (`docs/runbooks/`)
- [x] CI step 3: the `images` job in `ci.yml` (compose config and build of all images) passed on its first GitHub run (2026-12-05), together with all the Python and web jobs. The images are built but never started, so running the stack is still part of this milestone
- [x] CD: run and verify `cd.yml` and `infra/deploy/deploy.sh` for real (merge to `main` deploys). Done 2026-12-12: the manual run is green (`deploy ok`, all four containers up), and so is the run started by merging the docs PR to `main`
- [x] `cd.yml` and `infra/deploy/deploy.sh` written (not run). Builds on the host instead of pulling images; ECR is out of scope
- [x] AWS (owner, runbooks 02 to 06; runbook 01 budget alarm is optional and skipped): VPC and security groups, IAM roles, SSM parameters, RDS PostgreSQL in a private subnet, EC2 with Docker, CloudWatch log group
- [x] ALB with an ACM certificate, HTTP→HTTPS redirect, target group on EC2:3000 with health check `/healthz` (D37)
- [x] Catalog data on RDS (done 2026-12-12 through a private S3 bucket and a plain-SQL dump, runbook 07 part B): the Titan V2 provider already exists and is the default everywhere (M1, D34), so no re-embed is needed (same model ID and 1024 dimensions as local). Load the existing 1,000 dishes and their vectors into the RDS `catalog` schema (restore from the local database, or run the seed against RDS), then check that `/snapshot` returns 1,000 dishes whose `embedding_model` is `amazon.titan-embed-text-v2:0`. The EC2 role needs Bedrock access for Titan and the Haiku model
- [x] GitHub `production` environment and secrets (`AWS_DEPLOY_ROLE_ARN`, `AWS_REGION`, `EC2_INSTANCE_ID`)
- [x] Compose passes `DATABASE_URL` (and the AWS/Bedrock settings) to catalog and profile, and `DATABASE_URL`, `CATALOG_URL` and `PROFILE_URL` to the recommender, plus the agent settings: `BEDROCK_LLM_MODEL_ID` and `AWS_REGION` (empty model id turns the agent off), the optional `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_HOST`, and, only to override the defaults, `AGENT_TIMEOUT_SECONDS` (2.5) and `EMBED_TIMEOUT_SECONDS` (1.0); done in `docker-compose.yml`; Postgres now only runs under the `local-db` profile and `docker-compose.aws.yml` adds the CloudWatch log driver
- [x] Map database outages to 503 UNAVAILABLE instead of 500 INTERNAL (shared handler in `libs/common`)
- [x] Refresh backoff in `IndexProvider` when Catalog is down (30 s, `INDEX_RETRY_BACKOFF_SECONDS`)
- [x] E2E smoke against the deployed app (runbook 10): 30 of 30 steps passed on 2026-12-12 (the count is 30 or 31, one step runs only when the agent asks a question by itself)
- [ ] One park and wake (runbook 11), then the smoke test again

Deferred minors (found in the final M7 review, not fixed; see the rule in `CLAUDE.md`):
- [x] `.github/workflows/cd.yml`: `--timeout-seconds 1500` is SSM's delivery timeout, not an execution limit (that is the document parameter `executionTimeout`, default 3600). Harmless; set `executionTimeout` if a cap is wanted
- [x] `.github/workflows/cd.yml`: the poll loop treats every error as Pending (`|| echo Pending`), so a wrong IAM policy waits the full 25 minutes before the error shows. Count only the first few failures, or only `InvocationDoesNotExist`, as Pending
- [x] `infra/deploy/deploy.sh`: no deploy lock. After CD gives up (25 minutes) a manual or next deploy can run in parallel with the first. Add `flock -n` on a lock file
- [x] `infra/deploy/deploy.sh`: the health `curl` calls have no `--max-time`, so a hung endpoint can outlast the deadline. Add `--max-time 5`
- [x] Known limit: a failed health check leaves the new, broken containers running (no rollback); only a failed build or migration leaves the old stack untouched. Write it in the deploy runbooks
- [x] `infra/docker-compose.yml` and `docker-compose.aws.yml`: `${DATABASE_URL:?}` and `${AWS_REGION:?}` make ad-hoc `docker compose ps/logs` on the host fail unless the parameters are exported. Say in runbook 07 to use `docker ps` / `docker logs`
- [x] `infra/docker-compose.yml`: `AWS_REGION: ${AWS_REGION:-}` and `LANGFUSE_*: ${…:-}` pass an empty string (boto3 rejects `region_name=""`; an empty `LANGFUSE_HOST` may confuse the SDK). Use value-less pass-through keys
- [ ] `libs/common/src/dish_common/errors.py`: the 503 handler also covers non-outage `OperationalError` (wrong password, missing database, missing `sslmode`), so a bad `DATABASE_URL` looks like an outage; there is no test for `InterfaceError`. Mention it in the runbook 07 troubleshooting Test for `InterfaceError` added; the classification (a bad password still gives 503) is still open. Planned in `docs/superpowers/plans/2026-12-20-minor-fixes.md`.
- [x] `docs/runbooks/05-rds.md` and `04-ssm-parameters.md`: say "Credentials management: Self managed" (the default Secrets Manager rotation breaks the stored `DATABASE_URL`), and that a password with `#`, `?`, `%` or `:` must be percent-encoded or chosen from letters and digits
- [x] `docs/runbooks/06-ec2.md`: add a check that the instance metadata hop limit is at least 2 (containers fetch role credentials through it; with 1, Bedrock calls fail and the agent silently falls back)
- [x] `docs/runbooks/11-park-and-wake.md`: it points to the budget alert (runbook 01, now optional); add that a merge to `main` while parked makes CD fail, so rerun CD after waking
- [ ] `docs/superpowers/specs/2026-12-10-m7-deploy-design.md`: the status line still says "draft for the owner's approval"
- [x] Verified on the live site (2026-12-12): the agent reaches Bedrock. The `recommender` log shows `grounding guard replaced 0 of 2 reasons`, which only runs on model-written reasons, and Langfuse receives the traces (after removing the quotes that were typed into the `LANGFUSE_*` SSM values). The metadata hop limit check (see the item above) is still worth adding to runbook 06. Also settled: a PG17 dump does not restore into RDS 16 with `pg_restore` (runbook 07 now uses plain SQL), and `t3.small` plus 2 GB swap builds all images
- [x] `infra/check-compose.py` and CI: `docker compose config` does not validate logging driver options, so the invalid `awslogs-stream-prefix` (ECS-only) passed CI and failed only on the first deploy (fixed: `tag`). Add the allowed `awslogs-*` keys (`awslogs-region`, `awslogs-group`, `awslogs-create-group`, `tag`) to the check
- [x] `.github/workflows/cd.yml`: the step prints compose progress ("Container … Recreated") under the heading `--- deploy errors ---` (it is stderr); rename the heading to `--- deploy stderr ---` so a green run does not look broken
- [x] `docs/runbooks/07-first-deploy-and-data.md`: say that the M7 code must be merged to `main` before the first deploy (`deploy.sh` resets the server to `origin/main`; the M0 placeholder script on `main` fails with `ParameterNotFound`), and add the first-run errors seen on 2026-12-12: `invalid sslmode value "require   "` (trailing spaces in `DATABASE_URL`), `password authentication failed`, `database "dishfinder" does not exist` (the initial database name was left empty in runbook 05; create it from the `postgres` database)
- [x] `docs/runbooks/06-ec2.md`: Session Manager showed "not connected" until `AmazonSSMManagedInstanceCore` was attached to the role (runbook 03 step 2 was skipped); add it to the check list. Also note that in a Session Manager shell the user is `ssm-user` (not root), so `sudo -i` is needed before writing to `/root`
- [x] `docs/runbooks/04-ssm-parameters.md`: say that a parameter value is typed or pasted exactly as it is, with **no quotes** and no spaces or line breaks around it. A `LANGFUSE_HOST` saved as `"https://cloud.langfuse.com"` made the Langfuse exporter fail with `No connection adapters were found` on the live site (2026-12-12). `deploy.sh` could also reject or strip a value that starts with a quote
- [x] `docs/runbooks/09-github-cd.md`: add that many repeated "Assuming role with OIDC" lines mean the role trust is refusing the token (cancel and read CloudTrail), and that the run is slow only in that case

**Done when:** merging a PR to `main` automatically deploys, `https://<host>/api/*/health` returns OK for all 3 services, and the demo flow works on the deployed site.

## M8: Buffer and stretch ⬜
Only if M0–M7 are merged and deployed. Stretch candidates, in order: CloudWatch alarms → OpenAPI contract tests → SQS menu upload.

## M9: Freeze ⬜
- [x] Update `docs/spec.md` to match what was built (2026-12-16: scoring formula, next-set size, 23 scenarios, browser tests, status note)
- [x] README: what it is, how to run it, the deployed URL, a demo script (2026-12-16; the demo script has no time length)
