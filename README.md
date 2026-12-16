# Dish Finder

AI food helper for a Wolt-like app: suggests individual dishes, refined by 👍/👎, yes/no questions and free text. Mid-course project (Oz V'Ruach AI backend course). Part 2 (implementation) is due **12-12-2026**; staff review is on **15-12-2026**.

- **Live site:** https://dishfinder.oz-ai.click (parked between demos; see Deployment)
- **Spec (source of truth):** `docs/spec.md`
- **Why things are the way they are:** `docs/decisions.md`. Read it before proposing a design change.
- **What to build next:** `docs/plan.md`. Work one milestone at a time.

## Stack

- Python 3.12, FastAPI, Pydantic v2, httpx
- PostgreSQL (one schema per service), SQLAlchemy 2 + Alembic
- NumPy in-memory vector index (no pgvector in MVP)
- LangGraph for the agent; Langfuse for tracing
- pytest, hypothesis, pytest-benchmark; ruff
- LLM: Anthropic Claude through Bedrock (D33). Embeddings: Amazon Titan Text Embeddings V2 on Bedrock, 1024 dimensions (D34). Frontend: Next.js (D35). Python dependencies: uv (D36). Providers stay behind an interface so they can be swapped.
- **Local first (D38):** services and the web app run directly on your machine, and Bedrock API calls from your machine are allowed. Docker Compose and the deployment infrastructure (EC2, RDS, ALB for TLS, SSM, CloudWatch, CD) come only in M7. The Next.js web container is the only public entry point (D37). GitHub Actions runs CI.

## Repo layout (target)

```
services/
  catalog/        # restaurants, dishes, tags, embeddings, photo URLs
                  #   app/seed/: MenuVision → ~1,000 dishes, vocabulary mapping, embeddings, one Unsplash photo per dish type (optional)
  profile/        # demo user, favorites, exclusions, soft prefs, mock orders
  recommender/    # LangGraph agent, tools, NumPy index, sessions
web/              # UI (Next.js, Tailwind v4)
infra/            # docker-compose.yml, Postgres schema init, deploy scripts
contracts/openapi/  # optional per-service OpenAPI JSON
.github/workflows/  # ci.yml (every PR), cd.yml (merge to main → EC2)
docs/
```

Each service has its own `app/`, `tests/`, `Dockerfile`, `pyproject.toml` and Alembic migrations for **its own schema only**.

## Non-negotiable rules

1. **Exclusions are enforced in code, never by the LLM.** Filter before the agent, re-validate after it. The agent only chooses among the shortlist it was given.
2. **Validate every LLM output** with Pydantic: only unique shortlist IDs, re-check exclusions and already-shown dishes, at most one dish per restaurant per set, relaxed only when fewer than the requested number of restaurants are eligible, so a set always has the requested size when enough eligible dishes exist. Timeout (2.5 s), bad JSON or bad IDs → deterministic score-order fallback.
3. **Fail closed.** If Profile or Catalog is unreachable, return `UNAVAILABLE`. Never serve results without the exclusions.
4. **Service boundaries.** A service reads and writes only its own schema. Cross-service data goes over HTTP. No cross-schema queries and no cross-service foreign keys.
5. **Closed tag vocabulary.** Tags are Pydantic enums (see the spec, §5). Anything outside the vocabulary is rejected, never stored.
6. **One embedding model**, versioned and stored with each vector, for both dishes and free text.
7. **LLM budget:** 1 call per user action; free text is 2 (parse + agent). Every call traced in Langfuse.
8. **Errors:** `application/problem+json` (RFC 9457) with codes `VALIDATION`, `NOT_FOUND`, `CONFLICT`, `UNAVAILABLE`.
9. **Secrets** come from environment variables (SSM in production). Never commit them, and never log them.
10. **Tests never call real external services.** Mock the LLM, embeddings, Langfuse and Unsplash in CI.
11. **Stock photos** use the Unsplash hotlink URL, the credit text "Photo by {name} on Unsplash" and a link to the photographer's profile with UTM parameters (`photo_credit_url`), shown in the UI as "Illustrative photo"; a dish without a photo shows a placeholder.

## Workflow

- **Never commit to `main`.** One feature branch and one PR per milestone in `docs/plan.md`. Keep PRs small enough to review; the course grades PR history.
- Before opening a PR, run `ruff check`, `ruff format --check` and `pytest` for every service you touched.
- **Write the hard-filter property test before** the recommender pipeline (milestone M2).
- If an implementation choice changes the design, update `docs/spec.md` and add an entry to `docs/decisions.md` in the same PR.
- Ask before adding a new service, a new AWS resource or a heavy dependency.
- Prefer simple, explicit code over frameworks. Must-have scope comes before any stretch item (spec §11).

## Demo script

Run it on the live site, or locally after the services are up. Start from onboarding ("Use demo profile" resets the demo user).

1. **Onboarding:** on `/onboarding`, pick a few cuisines from the photo tiles, or click "Use demo profile".
2. **First suggestions:** `/` shows 2 dishes, each with a reason. Point out the restaurant and the reason text.
3. **Thumbs:** 👍 one dish and 👎 another. The next set changes.
4. **Never show:** choose "Never show..." on a dish and pick the restaurant. It does not come back in later sets.
5. **Question:** when the helper is unsure, it asks a yes/no question. Answer it or skip it.
6. **Free text:** type something like "something light, not pizza". Text it cannot map gets a rephrase message and changes nothing.
7. **Order:** open a dish and place a mock order, then look at `/settings` for the learned preferences.

The results reflect catalog tags only. The helper is not an allergy tool (spec §2).

## Commands

Run locally with no Docker. Services use ports 8001-8003 and the web app uses 3000.

```
# one-time setup (needs uv and Node 22)
(cd libs/common && uv sync)
(cd libs/embeddings && uv sync)
(cd services/catalog && uv sync)
(cd services/profile && uv sync)
(cd services/recommender && uv sync)
(cd web && npm ci && cp .env.example .env.local)

# run, one terminal each
# (all three services read DATABASE_URL from the root .env; the recommender also calls Catalog and Profile over HTTP)
cd services/catalog     && uv run --env-file ../../.env uvicorn app.main:app --port 8001
cd services/profile     && uv run --env-file ../../.env uvicorn app.main:app --port 8002
cd services/recommender && uv run --env-file ../../.env uvicorn app.main:app --port 8003
cd web && npm run dev

# check: each should return {"status":"ok",...} through the web proxy
curl http://localhost:3000/api/catalog/health
curl http://localhost:3000/api/profile/health
curl http://localhost:3000/api/recommender/health
curl http://localhost:3000/healthz

# tests and lint, per Python project (libs/common and services/<name>)
uv run pytest && uv run ruff check .
# web
cd web && npm test && npm run typecheck
# web E2E (needs all services running; install Chromium once with: cd web && npx playwright install chromium)
cd web && npm run e2e
```

API smoke test of the whole flow (about $0.02 of Bedrock; it RESETS the demo profile):

```
# local
uv run --project services/recommender python scripts/e2e_smoke.py \
  --recommender http://localhost:8003 --profile http://localhost:8002
# deployed: a non-local URL needs --yes-reset; --wait waits for a woken stack
uv run --project services/recommender python scripts/e2e_smoke.py \
  --recommender https://dishfinder.oz-ai.click/api/recommender \
  --profile https://dishfinder.oz-ai.click/api/profile --yes-reset --wait 300
```

### Deployment (AWS)

The deployed site is planned at `https://dishfinder.oz-ai.click` (M7; the AWS steps are done by hand, see `docs/runbooks/00-overview.md`). Merging to `main` deploys through `.github/workflows/cd.yml`. Between demos the server and database are stopped: park and wake in `docs/runbooks/11-park-and-wake.md`.

### Docker Compose stack

`infra/docker-compose.yml` is the stack that runs on EC2 (M7). It needs `DATABASE_URL` in the environment (RDS in production; `deploy.sh` reads it from SSM). The `postgres` service only starts with `--profile local-db`; with it, set `DATABASE_URL=postgresql://dishfinder:<password>@postgres:5432/dishfinder` in `infra/.env`. `infra/docker-compose.aws.yml` adds the CloudWatch log driver and is used on EC2 only. Check the rules with `python infra/check-compose.py`.

### Local database

One-time, needs sudo (replace nothing: `dishfinder` is the role name, and the second command prompts for its password):

```
sudo -u postgres psql -c "CREATE ROLE dishfinder LOGIN" -c "CREATE DATABASE dishfinder OWNER dishfinder"
sudo -u postgres psql -c "\password dishfinder"
cp .env.example .env    # then put that password in DATABASE_URL
```

Create the three schemas (catalog, profile, recommender) from `.env`:

```
psql "$(grep -m1 '^DATABASE_URL=' .env | cut -d= -f2-)" -v ON_ERROR_STOP=1 -f infra/postgres/init.sql
```

### Migrations and tests

```
# create the tables (from each service dir; all read DATABASE_URL from the root .env)
cd services/catalog && uv run --env-file ../../.env alembic upgrade head
cd services/profile && uv run --env-file ../../.env alembic upgrade head
cd services/recommender && uv run --env-file ../../.env alembic upgrade head

# tests, per project: libs/common, libs/embeddings, services/catalog, services/profile, services/recommender
# (they use throwaway schemas in the local database; ../../.env works from these directories)
# services/catalog tests need the seed group first: `uv sync --group seed` (test_cli.py imports pyarrow)
uv run --env-file ../../.env pytest
# services/recommender: the hypothesis property test runs with the normal suite; the 10k-dish benchmark is skipped by default, run it with:
cd services/recommender && uv run --env-file ../../.env pytest -o addopts="" tests/test_benchmark.py --benchmark-only -q
```

### Web app (local)

After the three services are running, open http://localhost:3000. Screens: `/onboarding` (favorite cuisines from photo tiles, hated ingredients, or "Use demo profile"), `/` (the helper: 2 dishes first, then 3, with 👍/👎, "Never show...", a question card, free text, "Ask me a question" and Order), `/dish/[id]`, `/order/[orderId]` (mock order confirmation) and `/settings` (favorites, exclusions, learned preferences, reset). The user id is still hard-coded (`USER_ID=1`).

The layout is Desktop by default (cards in a row). Open the app with `?phone=1` for the Phone layout (the single column); `?phone=0` returns to Desktop. The choice is remembered for the browser tab (`sessionStorage`, `df.layout`). Onboarding picks favorite cuisines from photo tiles (and ingredient exclusions); dish favorites from earlier profiles stay editable in Settings.

Tech view is off by default. Open the app with `?tech=1` (for example `http://localhost:3000/?tech=1`) to turn it on; `?tech=0` turns it off. The choice is remembered for the browser tab (`sessionStorage`, `df.tech`). When it is on, each card has a "How it was picked" slip and a session strip shows the session state from `GET /sessions/{id}/debug`.

Web unit tests (Vitest) cover the client logic in `web/lib/`; components have no unit tests. Browser tests (Playwright) are in `web/e2e`: keyboard focus and the demo flow, run with `npm run e2e` (needs the services running).

### Recommender (local)

`POST /sessions` creates a session (optional `required_tags`, `excluded_tags`, `preferred_tags`, each `"group:value"`). `POST /sessions/{id}/suggestions` returns 2 dishes the first time and 3 after that; `exhausted` is `true` when nothing is left. Needs Catalog (seeded), Profile and the Recommender running, and migrations `0001` and `0002` applied.

The body of `suggestions` is optional: `{"free_text": "something light", "ask": false}`.
- `free_text` (max 300 characters): one LLM call maps it to vocabulary tags, then the agent picks. Unmappable text, text that conflicts with the session's required or excluded tags, a parse failure, or no LLM configured gives `kind: "rephrase"` and changes nothing.
- `ask: true`: returns a yes/no question. It makes no LLM call and is not capped. If there is no useful question left, it returns score-order dishes with the message "Nothing useful to ask right now."
- Without a body, the agent either recommends or asks (at most 3 agent questions per session).

`POST /sessions/{id}/answers` takes `{"tag": "weight:light", "answer": "yes"}` (answers: `yes`, `no`, `skip`). The tag must be the pending question. `skip` stores no weight, never asks that tag again and returns dishes; the web offers it only for a question the agent chose to ask (`question.skippable`). Yes is +1.0 and no is -1.0 for that tag in this session. It only moves the score a little (`W_SESSION_TAGS=0.5`) and never makes a dish eligible or ineligible. Once the tag is accepted, the answer is recorded (weight, cleared pending question, answer event) even if no dishes are left. If the request fails with 503 (Profile or Catalog down), nothing is written and the answer stays pending. The next set comes back in the response.

Feedback and orders (all return the next set of dishes, except `orders` and `relax`):
- `POST /sessions/{id}/feedback` takes `{"dish_id": 1, "rating": "up"}` (or `"down"`) for a dish shown in the session. It changes the session (want vector and tag weights, constants in `app/feedback.py`) and also nudges the long-term weights of the dish's cuisine, dish type and ingredients in Profile (best effort, D54). The response has `learning`: `saved`, `failed` (Profile call failed; the thumb still counts) or `none`. It returns the next set (always dishes or exhausted, never a question).
- `POST /sessions/{id}/never-show` takes `{"dish_id": 1, "scope": "restaurant"}` (or `"dish"`, or `"ingredient"` with `"ingredient": "garlic"`). The ban is saved in Profile first and applies from the returned set on (also dishes or exhausted, never a question).
- `POST /sessions/{id}/orders` takes `{"dish_id": 1}` and returns 201 `{"order_id", "dish_id"}`. The dish must have been shown and must still pass the Profile exclusions; restaurant and tags come from Catalog.
- `GET /sessions/{id}/debug` (read-only, no lock, unauthenticated like every demo route) returns the session's tag weights, tags, shown count, asked tags, pending question, intent text, agent questions and the last 20 events. The web Tech view reads it.
- `POST /sessions/{id}/relax` clears the session's required tags, excluded tags and negative tag weights (Profile bans stay) and returns the session.
- Profile: `POST /profile/nudges` takes a list of `{tag, delta}` and adds each delta to that tag's long-term weight (clamped to ±2; 204). `PUT /profile/favorite-cuisines` replaces the favorite cuisines. Catalog: `GET /cuisines` lists the cuisines with their photo and credit.
- Profile: `POST /profile/orders` takes `{"dish_id", "restaurant_id", "tags"}`, saves a mock order and raises the tag and restaurant weights by 0.25 (cap 2.0, never lowering a higher weight).

Every response has `kind` (`suggestions`, `question` or `rephrase`) and `source` (`agent` or `fallback`). `source` is meaningful only for a `suggestions` response that contains dishes (`agent`: the LLM chose at least one of them; `fallback`: score order, because the LLM failed, was off, or none of its picks passed validation) and for a question the agent asked. A `rephrase` or exhausted response carries the default `"fallback"`, and the UI must not read it. A question the user asked for (`ask: true`) involves no LLM decision, although it also reports `source: "agent"`.

```
curl -X POST http://localhost:3000/api/recommender/sessions -H 'content-type: application/json' -d '{"required_tags": ["diet:vegetarian"]}'
curl -X POST http://localhost:3000/api/recommender/sessions/<id>/suggestions -H 'content-type: application/json' -d '{"free_text": "something light"}'
curl -X POST http://localhost:3000/api/recommender/sessions/<id>/answers -H 'content-type: application/json' -d '{"tag": "weight:light", "answer": "yes"}'
# -> {"suggestions": [{"id", "name", "restaurant_id", "restaurant_name", "price", "description", "tags", "reason", "score"}], "exhausted": false, "message": null, "kind": "suggestions", "source": "agent", "question": null}
```

Each LLM call has a 2.5 s limit (`AGENT_TIMEOUT_SECONDS`) and no retries. The free-text embedding has a 1 s limit (`EMBED_TIMEOUT_SECONDS`). The web proxy gives the Recommender 10 s, because free text makes two LLM calls.

**Langfuse (optional).** Set `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` (and `LANGFUSE_HOST` if you do not use the default) in `.env` to trace every LLM call with the prompt version (`m3-v2`) and token counts. Without the keys, tracing is a no-op. A Langfuse failure never fails a request.

**Latency probe.** This calls Bedrock, so run it only on purpose. From `services/recommender`:

```
uv run --env-file ../../.env python -m app.agent.probe --n 5
```

It sends one fixed agent prompt (built from a small made-up catalog, no real data) `n` times and prints the model id, each call's latency and tokens, p50 and max, and PASS or FAIL against the 2.5 s limit. It exits non-zero if any call errors.

### Seed (Catalog)

```
cd services/catalog
uv sync --group seed
uv run python -m app.seed --dry-run   # no database, no Bedrock (first run downloads the dataset; use --source PATH for a local file)
uv run --env-file ../../.env python -m app.seed   # real run: needs Bedrock access and a migrated database
```

With `BEDROCK_LLM_MODEL_ID` empty the seed uses keyword rules only for temperature, weight and dish type.

The dataset is pinned (D46). The first run downloads the pinned MenuVision file to `data/raw/menuvision.parquet` and checks its SHA-256; an existing file there is verified too. On a mismatch the seed stops and tells you to delete the file (to download it again) or to pass `--source PATH` (a file you pass is trusted).

The seed prints a `photos:` line in its summary (dish types and dishes with a photo). Photos need `UNSPLASH_ACCESS_KEY` (see below); without it, and with `--dry-run`, they stay empty.

### Cuisine photos (Catalog)

Onboarding cuisine tiles use the `cuisine_photo` table. Apply migration `0003` first (`uv run --env-file ../../.env alembic upgrade head` from `services/catalog`), then from `services/catalog`:

```
uv run --env-file ../../.env python -m app.seed.apply_cuisine_photos --dry-run   # no Unsplash request, no write
uv run --env-file ../../.env python -m app.seed.apply_cuisine_photos             # needs UNSPLASH_ACCESS_KEY and DATABASE_URL
```

It fetches one photo per cuisine and skips cuisines that already have one (`--refresh` replaces them). The real run needs `UNSPLASH_ACCESS_KEY` in the environment.

### Pinning a photo

When the automatic search gives no photo or a poor one for a dish type, pin a photo you chose (D49):

1. Find the photo's page on Unsplash. The photo ID is the last 11 characters of the page address, after the final hyphen (for `.../a-slice-of-pizza-with-melted-cheese-being-lifted-RqciGS0ypi0` the ID is `RqciGS0ypi0`).
2. Add `DishType.<type>: "<id>"` to `PINNED_PHOTOS` in `services/catalog/app/seed/photos.py`. The ID must be 6 to 20 letters, digits, `_` or `-`. A later reseed uses the pinned photo; if it cannot be fetched, the seed falls back to the normal search.
3. To update the existing database without a reseed, run from `services/catalog`, first with `--dry-run` (no key needed, no Unsplash request, no write; it prints how many dishes would change), then without it:

```
uv run --group seed --env-file ../../.env python -m app.seed.apply_photos --dry-run
uv run --group seed --env-file ../../.env python -m app.seed.apply_photos
```

The real run needs `UNSPLASH_ACCESS_KEY` and `DATABASE_URL`. It changes only `photo_url`, `photo_credit` and `photo_credit_url` of the dishes of pinned types, in one transaction, and never falls back to the search. It exits 2 if any pinned type was not applied. It costs 2 Unsplash requests per pinned type (photo details and the download ping); the demo limit is 50 per hour.

### Bedrock prerequisites

1. In the Bedrock console, enable model access for Titan Text Embeddings V2 and your Claude model, in one region.
2. Create an IAM user access key with Bedrock permission.
3. Fill `AWS_REGION` (`AWS_DEFAULT_REGION` also works), uncomment and fill `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`, and fill `BEDROCK_LLM_MODEL_ID` in `.env`: no spaces, no quotes.
4. Optional, for photos: create an app at unsplash.com/developers (Your apps -> New Application), copy its Access Key, uncomment `UNSPLASH_ACCESS_KEY` and fill it in `.env` (no quotes, no spaces). A demo app is limited to 50 requests per hour; the seed needs about 38. Without the key the seed still works and photos stay empty.
5. Never paste secrets into chat and never commit them (`.env` is git-ignored).

### Writing migrations safely

Alembic ALTER-style operations (`add_column`, `alter_column`, `create_index`, raw `op.execute`, ...) ignore the test schema mapping and would hit the real `catalog` schema. Every operation except `create_table` must pass `schema=current_schema()` from `services/catalog/migrations/_schema.py`. `env.py` adds a guard that refuses statements naming the real schema when the target is a throwaway one, and the test conftests compare a read-only fingerprint of the real schemas before and after the session, so the tests need a reachable database even when they are unit tests (D48).
