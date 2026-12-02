# Dish Finder

AI food helper for a Wolt-like app: suggests individual dishes, refined by 👍/👎, yes/no questions and free text. Mid-course project (Oz V'Ruach AI backend course). Part 2 (implementation) is due **12-12-2026**; staff review is on **15-12-2026**.

- **Spec (source of truth):** `docs/spec.md`
- **Why things are the way they are:** `docs/decisions.md`. Read it before proposing a design change.
- **What to build next:** `docs/plan.md`. Work one milestone at a time.

## Stack

- Python 3.12, FastAPI, Pydantic v2, httpx
- PostgreSQL 16 (one schema per service), SQLAlchemy 2 + Alembic
- NumPy in-memory vector index (no pgvector in MVP)
- LangGraph for the agent; Langfuse for tracing
- pytest, hypothesis, pytest-benchmark; ruff
- Docker Compose (local and EC2), Next.js web as the only public container, AWS ALB for TLS, GitHub Actions
- AWS: EC2, RDS, SSM Parameter Store, CloudWatch Logs
- LLM provider, embedding model and frontend framework are open decisions; see `docs/decisions.md`. Keep providers behind an interface so they can be swapped.

## Repo layout (target)

```
services/
  catalog/        # restaurants, dishes, tags, embeddings, photo URLs
  profile/        # demo user, favorites, exclusions, soft prefs, mock orders
  recommender/    # LangGraph agent, tools, NumPy index, sessions
web/              # UI
scripts/seed/     # MenuVision → ~1,000 dishes, vocabulary mapping, embeddings, Unsplash photos
infra/            # docker-compose.yml, Postgres schema init, deploy scripts
contracts/openapi/  # optional per-service OpenAPI JSON
.github/workflows/  # ci.yml (every PR), cd.yml (merge to main → EC2)
docs/
```

Each service has its own `app/`, `tests/`, `Dockerfile`, `pyproject.toml` and Alembic migrations for **its own schema only**.

## Non-negotiable rules

1. **Exclusions are enforced in code, never by the LLM.** Filter before the agent, re-validate after it. The agent only chooses among the shortlist it was given.
2. **Validate every LLM output** with Pydantic: only unique shortlist IDs, re-check exclusions and already-shown dishes, at most one dish per restaurant per set. Timeout (2.5 s), bad JSON or bad IDs → deterministic score-order fallback.
3. **Fail closed.** If Profile or Catalog is unreachable, return `UNAVAILABLE`. Never serve results without the exclusions.
4. **Service boundaries.** A service reads and writes only its own schema. Cross-service data goes over HTTP. No cross-schema queries and no cross-service foreign keys.
5. **Closed tag vocabulary.** Tags are Pydantic enums (see the spec, §5). Anything outside the vocabulary is rejected, never stored.
6. **One embedding model**, versioned and stored with each vector, for both dishes and free text.
7. **LLM budget:** 1 call per user action; free text is 2 (parse + agent). Every call traced in Langfuse.
8. **Errors:** `application/problem+json` (RFC 9457) with codes `VALIDATION`, `NOT_FOUND`, `CONFLICT`, `UNAVAILABLE`.
9. **Secrets** come from environment variables (SSM in production). Never commit them, and never log them.
10. **Tests never call real external services.** Mock the LLM, embeddings, Langfuse and Unsplash in CI.
11. **Stock photos** use the Unsplash hotlink URL plus a photographer credit, shown in the UI as "Illustrative photo".

## Workflow

- **Never commit to `main`.** One feature branch and one PR per milestone in `docs/plan.md`. Keep PRs small enough to review; the course grades PR history.
- Before opening a PR, run `ruff check`, `ruff format --check` and `pytest` for every service you touched.
- **Write the hard-filter property test before** the recommender pipeline (milestone M3).
- If an implementation choice changes the design, update `docs/spec.md` and add an entry to `docs/decisions.md` in the same PR.
- Ask before adding a new service, a new AWS resource or a heavy dependency.
- Prefer simple, explicit code over frameworks. Must-have scope comes before any stretch item (spec §11).

## Commands

Fill these in as they are created (M0):

```
# local stack
docker compose -f infra/docker-compose.yml up --build
# tests for one service
cd services/<name> && pytest
# lint
ruff check . && ruff format --check .
# seed
python scripts/seed/seed.py
```
