# Decision log

Decisions made while writing the spec, with the reasons and the alternatives rejected. Add a new entry whenever a design choice changes.

## Product and scope

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | Build an AI dish helper for a Wolt-like app, not a full delivery app | Real ordering needs billing and restaurant integration, which won't fit in 2 weeks; the helper is where the AI adds value | Full ordering app; Overwolf mod review; game support triage |
| D2 | Suggest **dishes**, not restaurants | Matches how undecided users think ("something light"), and lets smaller restaurants win orders | Restaurant-level recommendations |
| D3 | **Single resettable demo user**, no auth | Auth adds work without showing anything about the AI | Multi-user registration |
| D4 | Mock orders only | Removes payments, delivery and restaurant integration; a placed order is still the strongest feedback signal | Real checkout |
| D5 | No allergy-safety guarantee | Filters depend on menu tags, which can be incomplete | Advertising the app as allergy-safe |
| D6 | Business case = conversion of undecided sessions (DoorDash +25%, InfoQ +15% on open-ended queries, McKinsey 10–15%), framed as hypotheses validated by A/B tests | The platform earns per order; numbers come from other companies, so they're hypotheses, not promises | Unsourced "decision friction" wording |

## Feedback semantics

| # | Decision | Why | Rejected |
|---|---|---|---|
| D7 | Short **onboarding** (favorites + exclusions) | A question-only start feels tedious | Starting straight in question mode |
| D8 | 👍/👎 mean "more / less like this" and are **session-only** | They express a current want, not a lasting taste | Thumbs updating the long-term profile |
| D9 | Permanent bans only via **"Never show"** (optional menu after 👎) or Settings | Prevents one bad suggestion from hiding a restaurant forever by accident | 👎 auto-banning |
| D10 | Placed mock orders update long-term preferences | The strongest signal of real taste | Learning from thumbs |
| D11 | Refinement is an **unlimited loop**; thumbs, questions and free text can be mixed | Thumbs narrow slowly, questions narrow fast; both feed one session state, so they aren't redundant | A fixed number of rounds |
| D12 | **Cold start:** the agent asks first; no "most popular" | With one demo user there are no other users' orders to rank by | Popularity-based start |

## AI design

| # | Decision | Why | Rejected |
|---|---|---|---|
| D13 | **LangGraph agent is must-have**; tools are Python functions calling the services over HTTP | Staff review pushed toward LangGraph; "agents that call your services as tools" is a named course pattern | Plain function pipeline (was the plan before review) |
| D14 | The agent decides **recommend vs ask**; it never decides eligibility | A real agent decision with clear value, while safety stays deterministic | Free-roaming agent with full tool access |
| D15 | Pipeline: filter (code) → score (code) → agent picks + reasons → validate (code) → fallback | Hard constraints must be testable and guaranteed; the LLM handles what formulas can't ("warm but not heavy") and writes the reasons | LLM-only ranking; formula-only ranking |
| D16 | **RAG framing:** free text is embedded and used for retrieval; the top-10 records ground the answer | Staff asked whether RAG fits; without embedding free text, the retrieval would be weak | Claiming RAG while free text only maps to tags |
| D17 | Questions: code picks the tag closest to a 50/50 split; a template phrases it | Maximizes information per question and is deterministic and testable | LLM-invented questions |
| D18 | **Closed tag vocabulary** (Pydantic enums) | Free-form tags (`spicy` / `hot` / `fiery`) break filters and question selection | Free-form LLM tags |
| D19 | LLM sees the 10 candidates + session intent, feedback and taste summary; not the rest of the menu and not the exclusions | Keeps the prompt small and fast; reasons must cite only supplied fields; no global claims | Sending the whole menu |
| D20 | LLM budget: 1 call per action, 2 for free text (parse + agent, p95 < 5 s) | Caps cost and latency; free text is the one action where users accept a short wait | Combining parse and rerank in one prompt; skipping the rerank after free text |

## Data

| # | Decision | Why | Rejected |
|---|---|---|---|
| D21 | Seed from **MenuVision** (MIT, ~10k synthetic dishes with cuisine, ingredients, diet, spice, flavor, price range) | Rich tags out of the box; clean license for a public repo | Scraping Wolt (terms of use, unofficial scrapers); Souslab sample (no names or cuisines, ~2 items per restaurant, CC-BY-NC) |
| D22 | ~1,000 dishes in ~50 invented restaurants; benchmark on the full 10k | Enough variety for good questions and "less like this"; scale proven by a benchmark | 150 dishes (too few once filtered) |
| D23 | Compute **our own embeddings**, not the dataset's | Dishes and free text must share one vector space | MenuVision's precomputed vectors |
| D24 | **Illustrative Unsplash photos**, one per dish type/cuisine (refined by D47: one photo per dish type), stored at seed time as hotlink URL + credit | Real data would have per-dish photos; the UI needs pictures; Unsplash requires hotlinking and attribution | No photos; AI-generated images |

## Architecture and infrastructure

| # | Decision | Why | Rejected |
|---|---|---|---|
| D25 | Three services: Catalog, Profile, Recommender | The Recommender alone holds the LLM key, index and slow calls, so it can fail or scale independently; a modular monolith would also work, and the spec says so | One monolith; more services |
| D26 | **NumPy in-memory index** in the Recommender, refreshed from Catalog | Instant at 1,000 dishes, < 100 ms at 10k; no extra infrastructure | pgvector (deferred; swappable without API changes) |
| D27 | All services on **one EC2** in Docker Compose; only the public entry is reachable (superseded by D37: no nginx, the web container is the only published port) | One deploy target keeps CD simple; containers are private via the Docker network and security group | Lambda; services in a private subnet (would need a second instance + NAT) |
| D28 | RDS PostgreSQL in a private subnet, **one schema per service** | Data ownership without running three databases | A shared schema |
| D29 | **SQS menu-enrichment pipeline is stretch** | Not needed for the demo once the menu is seeded; RDS, CloudWatch and SSM cover "beyond the course" | SQS in must (earlier plan) |
| D30 | Fail closed (`UNAVAILABLE`) when Profile or Catalog is down | Never serve results that might ignore exclusions | Degrading by skipping exclusions |

## Testing and evaluation

| # | Decision | Why | Rejected |
|---|---|---|---|
| D31 | Property test: no result ever violates exclusions, even if the mocked LLM returns banned, unknown or duplicate IDs | The one guarantee AI-written code could silently break | Example-based tests only |
| D32 | AI eval: ~20 scenarios with acceptance criteria; metrics are compliance, **hit@2**, diversity and ungrounded-reason rate; **agent vs score-only** | Measures whether the AI is actually useful, not just whether it follows rules | Compliance-only evaluation |

## Tooling and providers (settled in M0)

| # | Decision | Why | Rejected |
|---|---|---|---|
| D33 | **LLM: Anthropic Claude**, Haiku 5.5 for the per-action agent calls (`claude-haiku-5-5`), behind a provider interface *(Amended in M1, 2026-12-02: Claude is called through Bedrock, Converse API, with the model ID in `BEDROCK_LLM_MODEL_ID`; no separate Anthropic key.)* | Cheap and fast enough for the < $0.01 per session target; structured output via tool use; the interface keeps it swappable | OpenAI (kept as a swap option, not built) |
| D34 | **Embeddings: AWS Bedrock default embedding model**, Amazon Titan Text Embeddings V2 (`amazon.titan-embed-text-v2:0`), fixed 1024 dimensions, model ID stored with each vector *(Amended in M1, 2026-12-02: now the embedding model for all environments, local included; supersedes D39.)* | Same AWS account and IAM role as the rest of the deploy; no second provider key. Titan V2 is Bedrock's default embedding model | OpenAI `text-embedding-3-small` (second key); local sentence-transformers (adds model weight to the EC2 image and CPU load) |
| D35 | **Frontend: Next.js** (TypeScript), built as a standalone server, with its `/api/*` route handler proxying to the services (D37) | The user chose it; standalone output keeps the container small | Plain HTML + JS (simpler but no component structure); Vite SPA |
| D36 | **Python dependencies: uv**, one `pyproject.toml` and `uv.lock` per service, Python 3.12 | Fast, lockfiles, same commands in CI and Docker | pip-tools; poetry |
| D37 | **No nginx.** The Next.js web container is the only public container: a route handler forwards `/api/<service>/...` to the services with an allow-list and a 3 s timeout; an AWS ALB terminates TLS | nginx was one more proxy to run; the web container already serves the UI | nginx in front of the stack; Caddy on the host; Next.js rewrites (destinations are fixed at build time) |
| D38 | **Local first:** M0–M6 run on one machine (services and web started directly, local PostgreSQL, local embeddings, no Docker, no AWS). Deployment moves to its own milestone M7 at the end *(Amended in M1, 2026-12-02: Bedrock API calls from the developer's machine are allowed; deployment infrastructure (EC2, RDS, ALB, CD) still comes last, in M7.)* | The project is large; the core flow should be proven locally before adding deployment layers. Docker isn't available on the dev machine | Deploy-first (the earlier plan); keeping CD and AWS setup in M0 |
| D39 | **Local embeddings:** `EmbeddingProvider` interface with `BAAI/bge-small-en-v1.5` (sentence-transformers, 384 dimensions) as the default; the model ID is stored with each vector. Bedrock Titan V2 returns as a second provider in M7 *(Superseded by D34 on 2026-12-02: Titan Text Embeddings V2 on Bedrock is used everywhere; kept as history.)* | Runs on CPU with no key and no cost, and gives real vectors, so recommendations behave realistically. English only, confirmed by the user: MenuVision is English and free text is English, so the English variant fits (it would not embed Hebrew well) | Bedrock locally (needs AWS credentials and billing); fake hashed vectors (can't show whether recommendations work) |

## M1 decisions (2026-12-02)

| # | Decision | Why | Rejected |
|---|---|---|---|
| D40 | **Vocabulary extensions:** diet adds `halal`, `dairy_free`, `nut_free`; spice adds `very_hot`; flavor is savory, sweet, sour, umami, smoky, herby, rich (dataset `tangy` → `sour`, `spicy` → `savory`); cuisine is the dataset's 20 values; dish_type is 19 values; ingredient is the normalized names present in at least 15 of the 10,037 dishes (322 names at first; 313 after the cleanup in D45). `middle_eastern` is dropped | The dataset already uses these values, so mapping loses nothing; a frequency floor keeps the ingredient list usable for filtering and questions | Keeping the spec's short lists; `middle_eastern` as a cuisine (the data has israeli, lebanese, turkish, persian) |
| D41 | **Enrichment:** Claude on Bedrock (10 dishes per call, output validated against the vocabulary) fills temperature, weight and dish_type when `BEDROCK_LLM_MODEL_ID` is set; keyword rules are the per-dish fallback and the default. Rule design: vegetarian/vegan-tagged dishes are never typed grilled_meat or seafood, dessert dishes get no weight, and a sweet-flavor dessert fallback was rejected after measurement. The rule enricher's vegetarian/vegan-tag guard (dietary tags override protein words) is not applied on the Claude path, so the two enrichers differ by design; the rule path is only the fallback | The seed must work without Bedrock and never store an out-of-vocabulary value. Measured on the 10,037 dishes, the rules give about 13.5% `other` and about 56% with a weight | LLM only (no offline path); rules only (weaker types); the sweet-flavor dessert fallback (too many false desserts) |
| D42 | **The seed lives in the Catalog service** (`python -m app.seed`; `--dry-run` runs with no database and no Bedrock). Heavy dependencies sit in the `seed` uv group. Dish ids are MenuVision `dish_id`; 50 dishes per cuisine; 50 restaurants (the 10 largest cuisines get 3, the other 10 get 2) | The Catalog owns the data it writes, so no cross-schema access; the group keeps the service's runtime image light | A top-level `scripts/seed/` (would write to Catalog's schema from outside the service) |
| D43 | **Tests** use throwaway schemas in the local database (`temp_schema_engine`) and stubbed Bedrock clients. CI uses a Postgres service and has no AWS credentials | Real schema behavior without touching real data; keeps the rule that tests never call real external services | SQLite (differs from Postgres); mocking the database |
| D44 | **Data-quality finding:** MenuVision's dietary tags contradict dish names in about 265 dishes (for example "Scallop Ceviche" tagged vegan), so tags are unreliable and the helper must never be presented as allergy-safe (restates D5) | Found while measuring the mapping | Trusting the tags as given |
| D45 | **Vocabulary cleanup:** `leaves` is normalized to `leaf` (grape leaf, lime leaf), `chilli` is merged into `chili`, and vague names are dropped through `VAGUE_INGREDIENTS` (herb, spice, vegetable, sauce, oil, water, salt, broth). `sugar` and `flour` stay. The ingredient vocabulary is now 313 names (was 322) | Vague names match too many dishes to help filtering or questions; plural and spelling variants split one ingredient into two | Keeping the 322 names as first generated |
| D46 | **Dataset pin:** the seed downloads MenuVision from revision `19092ed5256cd0267691e6ce964c4c899271cedb`, file `data/train-00000-of-00001.parquet`, and checks its SHA-256 (`7bb41b82956a5f8cd5b69eb0e1d16fd62df2c8251d09f85dd27b38262fc35654`). A mismatching or interrupted download leaves no partial file; an existing local file at the default path is verified; a file passed with `--source` is trusted | `main` can change under us, and with it dish ids, the vocabulary and the favorites that point at dish ids | Downloading from `main` |
| D47 | **Photos (refines D24):** one Unsplash photo per dish type (19 searches plus 19 download pings, about 38 requests, under the demo limit of 50 per hour), so all dishes of one type share one illustrative photo. The URL is hotlinked; the credit is the text "Photo by {name} on Unsplash" plus a link to the photographer's profile with `utm_source=dish_finder&utm_medium=referral`. The new nullable column `catalog.dish.photo_credit_url` (migration 0002) is returned by `GET /dishes` and `GET /dishes/{id}` but not in `/snapshot`. The provider stops after a 401, 403 or 429; the key is sent only to `api.unsplash.com` over https. Photos are optional: without `UNSPLASH_ACCESS_KEY`, and under `--dry-run`, the seed uses `NullPhotoProvider` and leaves the photo fields NULL | Photos are illustrative, so one per type is enough and fits the demo rate limit | One photo per (dish type, cuisine): about 380 searches, which needs Unsplash production approval |
| D48 | **Migration safety:** Alembic ALTER-style operations ignore SQLAlchemy's `schema_translate_map`. An early draft of migration 0002 once altered the real `catalog.dish` during a test run (reverted, data intact). Safeguards: every non-`create_table` operation passes `schema=current_schema()` from `migrations/_schema.py`; `env.py` installs a fail-fast `before_cursor_execute` guard when the target schema is not the default, refusing statements that name the real schema; the test conftests record a read-only fingerprint of the real `catalog` and `profile` columns and `alembic_version` at session start and assert it is unchanged at the end, so even pure unit tests need a reachable database | The throwaway-schema tests (D43) must never touch real data | Relying on review alone |
| D49 | **Pinned photos (refines D47):** a dish type can be pinned to a hand-picked Unsplash photo in `PINNED_PHOTOS` (`services/catalog/app/seed/photos.py`); today only `pizza` is pinned, to photo `RqciGS0ypi0`, because the automatic search returned nothing usable for it. The seed fetches a pinned photo with `GET /photos/{id}` (the ID must match `^[A-Za-z0-9_-]{6,20}$`) and, if that fetch fails, falls back to the normal search. `python -m app.seed.apply_photos [--dry-run]` writes only `photo_url`, `photo_credit` and `photo_credit_url` of the dishes of pinned types, in one transaction, so the existing database gets the pinned photo without a full reseed; it never falls back to the search, prints one fixed line per pinned type, and exits 2 if any pinned type was not applied (the successful ones are still committed). `--dry-run` needs no key, makes no Unsplash request and writes nothing. Cost: 2 requests per pinned type (photo details plus the download ping), under the demo limit of 50 per hour. Same attribution rules as D47: credit text "Photo by {name} on Unsplash", profile link with `utm_source=dish_finder&utm_medium=referral` | The automatic search can return nothing or a poor photo, as it did for `pizza`; a pin in code survives every reseed, and the apply command avoids a full reseed (about 38 requests, Bedrock calls) just to fix one photo | Editing photo columns by hand in the database (lost on the next reseed); a second search term per type (still not a guaranteed good photo) |

## M2 decisions (2026-12-05)

| # | Decision | Why | Rejected |
|---|---|---|---|
| D50 | **Recommender core:** the Recommender keeps a NumPy index built from Catalog `/snapshot` (tags as a `group:value` boolean matrix, normalized float32 embeddings). It loads lazily on first use and refreshes after `INDEX_TTL_SECONDS=300`; if a refresh fails the old index is kept until `INDEX_MAX_STALE_SECONDS=900`, after which requests get `UNAVAILABLE`. The Profile is fetched on every suggestions request. Exclusion logic lives in one function (`filter_mask`) and every picker, including the later LLM, must pass one validator (`validate_picks`); the picker gets a frozen copy of the shortlist and non-int picks are dropped. Shortlist size 10; 2 suggestions in the first set, 3 in later sets; one dish per restaurant per set. `POST /sessions` accepts optional required/excluded/preferred tags (`group:value`, checked against the vocabulary; a tag in both required and excluded is a 422 `VALIDATION`), and a `suggestions` event is written per non-empty set. The Langfuse SDK waits for M3: M2 has only a tracer interface with a no-op default. The novelty term is wired but constant 0 until M4 (there is no order endpoint yet). Suggestions carry no photos (the snapshot has none, D47); the UI fetches them from Catalog `GET /dishes/{id}`. Measured: 10,000 dishes x 1024 dimensions, 733 eligible, median 3.0 ms for retrieval and scoring (limit 100 ms, NFR6) | An in-memory index is fast and keeps exclusions in code; the stale limit stops the helper from serving a very old catalog (fail closed); exclusions come from Profile on every request, never from the cache; one filter and one validator mean there is one place to get exclusions wrong, and one place to test | Querying Catalog on every request (slow, and Catalog down means no results); pgvector (the stack decision is a NumPy index); the Langfuse SDK in M2 (no LLM call to trace yet) |
