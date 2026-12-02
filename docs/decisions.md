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
| D24 | **Illustrative Unsplash photos**, one per dish type/cuisine, stored at seed time as hotlink URL + credit | Real data would have per-dish photos; the UI needs pictures; Unsplash requires hotlinking and attribution | No photos; AI-generated images |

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
| D33 | **LLM: Anthropic Claude**, Haiku 5.5 for the per-action agent calls (`claude-haiku-5-5`), behind a provider interface | Cheap and fast enough for the < $0.01 per session target; structured output via tool use; the interface keeps it swappable | OpenAI (kept as a swap option, not built) |
| D34 | (For the deployed build, M7; local default is D39) **Embeddings: AWS Bedrock default embedding model**, Amazon Titan Text Embeddings V2 (`amazon.titan-embed-text-v2:0`), fixed 1024 dimensions, model ID stored with each vector | Same AWS account and IAM role as the rest of the deploy; no second provider key. Titan V2 is Bedrock's default embedding model | OpenAI `text-embedding-3-small` (second key); local sentence-transformers (adds model weight to the EC2 image and CPU load) |
| D35 | **Frontend: Next.js** (TypeScript), built as a standalone server, with its `/api/*` route handler proxying to the services (D37) | The user chose it; standalone output keeps the container small | Plain HTML + JS (simpler but no component structure); Vite SPA |
| D36 | **Python dependencies: uv**, one `pyproject.toml` and `uv.lock` per service, Python 3.12 | Fast, lockfiles, same commands in CI and Docker | pip-tools; poetry |
| D37 | **No nginx.** The Next.js web container is the only public container: a route handler forwards `/api/<service>/...` to the services with an allow-list and a 3 s timeout; an AWS ALB terminates TLS | nginx was one more proxy to run; the web container already serves the UI | nginx in front of the stack; Caddy on the host; Next.js rewrites (destinations are fixed at build time) |
| D38 | **Local first:** M0–M6 run on one machine (services and web started directly, local PostgreSQL, local embeddings, no Docker, no AWS). Deployment moves to its own milestone M7 at the end | The project is large; the core flow should be proven locally before adding deployment layers. Docker isn't available on the dev machine | Deploy-first (the earlier plan); keeping CD and AWS setup in M0 |
| D39 | **Local embeddings:** `EmbeddingProvider` interface with `BAAI/bge-small-en-v1.5` (sentence-transformers, 384 dimensions) as the default; the model ID is stored with each vector. Bedrock Titan V2 returns as a second provider in M7 | Runs on CPU with no key and no cost, and gives real vectors, so recommendations behave realistically. English only, confirmed by the user: MenuVision is English and free text is English, so the English variant fits (it would not embed Hebrew well) | Bedrock locally (needs AWS credentials and billing); fake hashed vectors (can't show whether recommendations work) |
