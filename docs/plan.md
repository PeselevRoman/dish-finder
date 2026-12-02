# Build plan

One milestone = one feature branch = one PR into `main`. Merge only when CI is green. Dates assume spec approval by 03-12; Part 2 is due **12-12**.

**Status:** ⬜ not started · 🟨 in progress · ✅ merged

## M0: Skeleton and deploy pipeline (04-12) 🟨
Branch: `feat/m0-skeleton`
- [x] Settle the open decisions in `docs/decisions.md` (D33–D36)
- [x] Repo layout from `CLAUDE.md`; each service is a FastAPI app with `GET /health`
- [x] `infra/docker-compose.yml`: web, 3 services, local Postgres; only web publishes a port; nginx removed (D37)
- [x] Shared conventions: RFC 9457 error handler, settings from env vars, structured logging (`libs/common`)
- [x] `ci.yml`: ruff + pytest for each service on every PR (not yet run on GitHub)
- [x] `cd.yml`: on merge to `main`, runs `infra/deploy/deploy.sh` on EC2 via SSM (not yet run). Deviation: builds on the host instead of pulling images; ECR is out of M0
- [ ] AWS: EC2 + security groups, RDS in a private subnet, SSM parameters, CloudWatch log driver (manual setup, not started)

**Done when:** merging a PR to `main` automatically deploys, and `https://<host>/api/*/health` returns OK for all 3 services. The public entry is the ALB → web container (D37).

## M1: Catalog, Profile and seed data (05-12) ⬜
Branch: `feat/m1-catalog-profile`
- [ ] Catalog schema + Alembic: `restaurant`, `dish` (embedding, embedding_model, photo_url, photo_credit, published), `dish_tag`
- [ ] Tag vocabulary as Pydantic enums (spec §5), shared by the seed script and the Recommender
- [ ] Catalog API: list/get dishes, published snapshot endpoint (dishes + tags + embeddings)
- [ ] Profile schema + API: `demo_user`, `hard_pref`, `preferable`, `order`; reset endpoint
- [ ] Seed script: MenuVision → ~1,000 dishes / ~50 restaurants → ILS prices → vocabulary mapping → LLM fills temperature/weight/dish_type → embeddings → Unsplash photo per dish_type/cuisine
- [ ] API tests for both services (test DB), with the seed's LLM, embedding and Unsplash calls mocked

**Done when:** the seed runs end to end, the Catalog snapshot returns ~1,000 tagged, embedded dishes with photos, and Profile CRUD works.

## M2: Recommender core: search, validate, fallback (06-12) ⬜
Branch: `feat/m2-recommender-core`
- [ ] **First:** property test (`hypothesis`). For random catalogs and exclusions, with a mocked LLM returning banned / unknown / duplicate / non-shortlist IDs, no result ever violates the constraints
- [ ] NumPy index loaded from the Catalog snapshot, with periodic refresh
- [ ] `search_dishes`: filter (exclusions, session tags, already shown) → score (cosine + tags + long-term prefs + novelty) → top 10
- [ ] Output validator (unique shortlist IDs, re-check exclusions, one per restaurant) + score-order fallback
- [ ] Sessions + `session_event` in the Recommender schema
- [ ] `UNAVAILABLE` when Profile or Catalog can't be reached
- [ ] Benchmark: < 100 ms on 10k dishes, without the LLM
- [ ] Langfuse client wired in (no-op in tests)

**Done when:** `POST /sessions` and `POST /sessions/{id}/suggestions` return valid dishes with no LLM at all (fallback path), and the property test passes.

## M3: LangGraph agent, questions and free text (07-12) ⬜
Branch: `feat/m3-agent`
- [ ] Graph: `get_context` → (free text? `parse_intent`) → `search_dishes` → agent (recommend or ask) → validate / `best_question` → respond
- [ ] Agent prompt: 10 candidates + session intent, feedback and taste summary; structured JSON output; reasons cite only supplied fields; no global claims
- [ ] `best_question`: tag closest to a 50/50 split, fixed templates; user can request a question directly
- [ ] Free text: parse into required/excluded/preferred tags (validated) + embed and blend into the want vector; unmappable → "please rephrase"
- [ ] 2.5 s timeout; every call traced in Langfuse with the prompt version
- [ ] Graph-routing tests with a fake LLM; fallback tests (timeout, bad JSON, bad IDs)

**Done when:** the helper works end to end through the API with the real LLM, and CI passes with the LLM mocked.

## M4: Feedback, Never show and orders (08-12) ⬜
Branch: `feat/m4-feedback-orders`
- [ ] Thumbs: Rocchio update (`want_vec ± α/β·dish_vec`, normalize) + tag weights; session only
- [ ] Never show: optional after 👎; persists a restaurant/dish ban or hated ingredient in Profile; applies on the next request
- [ ] Mock order through the Recommender: check the dish was shown and is eligible → Catalog canonical data → Profile saves the order and updates preferences in one transaction
- [ ] No dish repeated within a session; "no candidates left" message with an option to relax preferences

**Done when:** the full loop (suggest → feedback → new suggestions → order → preferences changed) passes an integration test.

## M5: UI (09-12) ⬜
Branch: `feat/m5-ui`
- [ ] Screens: onboarding, settings, helper (cards with photo, name, restaurant, price, reason), dish details, mock order confirmation
- [ ] 👍/👎 with the optional "Never show" menu, question card, free-text box, "ask me a question" button
- [ ] Photo credit: "Illustrative photo · {photographer} / Unsplash" with profile link
- [ ] Clear `UNAVAILABLE` and "no candidates" states

**Done when:** the demo flow works by clicking through the deployed site.

## M6: Evaluation and hardening (10-12) ⬜
Branch: `feat/m6-eval`
- [ ] ~20 eval scenarios with acceptance criteria; metrics: compliance, hit@2, diversity, ungrounded-reason rate; agent vs score-only
- [ ] Tune prompt and scoring weights from the results; record them in the PR
- [ ] E2E smoke against EC2 after deploy
- [ ] Check the cost per session in Langfuse (< $0.01 target)

**Done when:** eval results are in the repo (`docs/eval.md`) and the E2E smoke passes on the deployed app.

## M7: Buffer and stretch (11-12) ⬜
Only if M0–M6 are merged and deployed. Stretch candidates, in order: CloudWatch alarms → OpenAPI contract tests → SQS menu upload.

## M8: Freeze (12-12) ⬜
- [ ] Update `docs/spec.md` to match what was built
- [ ] README: what it is, how to run it, the deployed URL, a demo script for the 20-minute review
