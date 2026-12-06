# Dish Finder: technology stack

What we present at the review. **Built** means it exists and is tested today (M0–M4). **Planned** means it is in the plan but not built yet (M5 web UI, M6 evaluation, M7 AWS deployment).

## At a glance

```mermaid
flowchart LR
    B[Browser] --> W["Web<br/>Next.js 15 + React 19<br/>TypeScript"]
    W --> REC["Recommender<br/>FastAPI + LangGraph"]
    W --> PROF["Profile<br/>FastAPI"]
    W --> CAT["Catalog<br/>FastAPI"]
    REC --> PROF
    REC --> CAT
    REC --> BR["AWS Bedrock<br/>Claude Haiku 4.5<br/>Titan Embeddings V2"]
    REC -.-> LF["Langfuse<br/>tracing"]
    REC & PROF & CAT --> DB[("PostgreSQL<br/>one schema per service")]
```

## By layer

| Layer | Technology | Why | Status |
|---|---|---|---|
| Web app | Next.js 15, React 19, TypeScript 5.8; `/api/<service>` proxy with per-service timeouts | One public entry point; the proxy keeps the services off the internet | Proxy built; UI is M5 |
| Services | Python 3.12, FastAPI, Pydantic v2, Uvicorn | Typed request/response models; RFC 9457 errors (`application/problem+json`) with stable codes | Built |
| Service split | Catalog (menu, tags, embeddings), Profile (preferences, bans, orders), Recommender (sessions, agent) | Each service owns its data and can fail or be redeployed alone | Built |
| Agent | LangGraph: 7-node graph (context, intent parsing, search, agent, question, validation, response) | Code retrieves, filters and ranks; the model only chooses and explains | Built (M3) |
| LLM | Claude Haiku 4.5 on AWS Bedrock (Converse API, forced tool use), 2.5 s timeout per call, no retries | Cheap and fast; structured output through tools | Built |
| Embeddings | Amazon Titan Text Embeddings V2 (1024 dimensions) | One fixed model for dishes and user text | Built |
| Retrieval | NumPy in-memory index loaded from Catalog's snapshot (refreshed every 5 minutes), cosine similarity plus tag scoring | Instant at about 1,000 dishes (benchmarked at 10,000); no vector database needed | Built |
| Personalisation | Rocchio update of the session vector from 👍/👎; long-term weights from mock orders | Session feedback changes intent; orders change taste | Built (M4) |
| Safety | A single `filter_mask` for every exclusion; validation re-checks every LLM pick; fail closed (503) when Profile or Catalog is down | Bans and hated ingredients can never be bypassed by the model | Built |
| Database | PostgreSQL, one schema per service, SQLAlchemy 2 (sync) with psycopg 3, Alembic migrations | Clear ownership; no cross-service foreign keys | Built |
| Observability | Langfuse tracing of each LLM call (prompt version, tokens, latency) | See what the agent did and what it cost | Built; CloudWatch is M7 |
| Quality | pytest, hypothesis (property tests of the no-violation guarantee), pytest-benchmark, Vitest, ruff | The guarantee that no result violates a ban is tested with random catalogs and hostile model output | Built |
| CI | GitHub Actions: lint and tests for every service on each pull request | Every change goes through a branch and a PR | Built |
| Packaging | uv for Python dependencies, npm for the web app, Docker images per service, Docker Compose | One command per service; reproducible images | Images and Compose written; deployment is M7 |
| Cloud (deploy) | AWS: ALB with ACM certificate for HTTPS, EC2 running Docker Compose, RDS PostgreSQL in a private subnet, SSM Parameter Store for secrets, CloudWatch Logs | Least-privilege IAM; only the web container is public | Planned (M7) |
| CD | GitHub Actions deploys to EC2 on merge to `main` through SSM | Automatic deploys | Workflow written; first real run is M7 |
| Evaluation | About 20 fixed scenarios with the real model, compared against score-order only: constraint compliance, hit@2, restaurant diversity, ungrounded-reason rate | Shows the agent's value and checks cost per session | Planned (M6) |
| Data | Seeded catalog of 1,000 dishes with a closed tag vocabulary and illustrative Unsplash photos (credits stored) | Reproducible demo data | Built |

## The flow we demo

1. A returning user gets 2 suggestions, or a question if the agent needs one.
2. 👍/👎 and free text refine the next 3 suggestions.
3. "Never show" saves a restaurant, dish or ingredient ban in Profile, and it applies from the next request.
4. A mock order is checked (shown, still allowed), saved by Profile, and raises long-term preferences.
5. If nothing is left, "relax preferences" clears the session's soft limits and keeps the bans.

## Numbers worth quoting

- Cost per session: about $0.009–$0.012 against a $0.01 target (levers noted in the M6 plan).
- LLM timeout 2.5 s with a score-order fallback; embedding timeout 1.0 s; web proxy timeout 10 s for the Recommender.
- Tests today: 221 Catalog, 38 Profile and 422 Recommender tests pass, including property tests of the exclusion guarantee.

## What is not in the stack on purpose

pgvector and Lambda were considered and deferred, because in-memory search is enough at this size and one deploy target keeps CD simple. A menu upload queue (SQS), CloudWatch alarms and contract tests are stretch items after the demo is deployed.
