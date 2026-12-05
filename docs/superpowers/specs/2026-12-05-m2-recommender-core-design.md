# M2: Recommender core, design

Date: 2026-12-05. Branch: `feat/m2-recommender-core`. Source: `docs/plan.md` (M2), `docs/spec.md` §4, §5, NFR1, NFR3, NFR6. Local-first (D38): everything runs on the dev machine, no LLM, no Bedrock.

## Intent and why

The Recommender's deterministic core: given the demo user and a session, return dishes that are guaranteed to respect every exclusion, ranked by taste, with no LLM involved. This is the safe floor for the whole product: M3 (LLM agent) only chooses among what this core hands it, and falls back to it on any failure. The course grades the constraint guarantee (NFR1), so the property test is written first.

## Goals

- `POST /sessions` and `POST /sessions/{id}/suggestions` return valid dishes with no LLM.
- No result ever violates persistent exclusions, session required/excluded tags, or already-shown status, whatever a picker (later the LLM) returns. Covered by a `hypothesis` property test, written before the pipeline.
- Catalog snapshot held in a NumPy index; retrieval and scoring under 100 ms on 10,000 dishes (benchmark, no network).
- Fail closed: Profile or Catalog unreachable (or index too stale) gives `UNAVAILABLE`, never unfiltered results.

## Non-goals

- No LLM, no agent graph, no free-text parsing, no `best_question` (M3). No thumbs, never-show writes, orders (M4). No UI (M5).
- No Langfuse SDK yet (see calls below). No pgvector. No new service.
- Not allergy-safe: the guarantee covers catalog metadata only (D44).

## Anti-goals (a failure even if tests pass)

- Any code path that serves dishes without having applied the Profile exclusions.
- Exclusion logic living anywhere other than the pure filter function (one place, one test target).

## Constraints

Spec rules 1-4, 8, 9 (README "Non-negotiable rules"). The Recommender reads and writes only the `recommender` schema; Catalog and Profile data comes over HTTP using the existing endpoints (`GET /snapshot`, `GET /profile`); no changes to those services. Migrations follow D48 (`schema=current_schema()` helper, env.py guard); tests use throwaway `t_*` schemas.

## Approaches considered

1. **In-memory NumPy index, lazily loaded and refreshed by age (chosen).** Tags encoded as a boolean matrix (dishes x tags), embeddings as a normalized float32 matrix. Filter and score are vectorized, so 10k dishes is well under 100 ms. The spec already mandates it.
2. Query Catalog per request. Rejected: network on the hot path, breaks NFR6, no vectorization.
3. pgvector in Catalog. Rejected by spec (no pgvector in MVP, D-record on the stack).

Within approach 1, the user chose to let `POST /sessions` accept initial required/excluded/preferred tags (decision of 2026-12-05), so session constraints are testable now and the UI can reuse them.

## Design

**Layout** (`services/recommender/app/`): `settings.py` (URLs, TTLs), `clients.py` (httpx wrappers for Catalog and Profile, errors mapped to `UnavailableError`), `index.py` (`CatalogIndex` built from the snapshot), `search.py` (pure `filter_and_score`), `validate.py` (pure `validate_picks`, the one-place safety check, reused by M3), `suggest.py` (orchestration: context, search, pick, fallback), `models.py` + `migrations/` (sessions), `routes.py`, `schemas.py`.

**Index.** Built from `GET /snapshot`: dish ids, restaurant ids, normalized embeddings, a boolean tag matrix over the closed vocabulary (`group:value` columns). Rebuilt only when the snapshot `version` changes. Loaded lazily on first use (the service starts even if Catalog is down). Refreshed when older than `INDEX_TTL_SECONDS` (default 300); if a refresh fails the old index is kept until it is older than `INDEX_MAX_STALE_SECONDS` (default 900), after which requests get `UNAVAILABLE`. No index at all gives `UNAVAILABLE`. An embedding-model or dimension change in the snapshot replaces the index whole.

**Context per request** (`get_context`). Profile is fetched on every suggestions request, so a new ban applies on the next call. Exclusions: `banned_restaurant` (restaurant id), `banned_dish` (dish id), `hated_ingredient` (dishes with tag `ingredient:<name>`). Long-term preferences: Profile `preferables` of type `tag` and `restaurant`, with weights.

**Sessions.** `POST /sessions` body (all optional): `required_tags`, `excluded_tags`, `preferred_tags`, each a list of `"group:value"` strings validated against the vocabulary (same format as Profile preferables). A tag in both required and excluded gives `VALIDATION`. It fetches Profile favorites and sets `want_vec` to the normalized mean of the favorites' embeddings (none, or favorites not in the index, means no want vector). Returns 201 with `{id (UUID), required_tags, excluded_tags, preferred_tags, status: "active"}`. `POST /sessions/{id}/suggestions` returns `{suggestions: [...], exhausted: bool, message}`; unknown id gives `NOT_FOUND`.

**Filter then score** (`search.py`, pure, takes arrays and plain values):
1. Remove: banned restaurants and dishes, hated ingredients, any dish carrying a session-excluded tag, any dish missing a session-required tag (all required tags must be present; a missing tag never counts as "absent from the dish" for allergens, per spec §5), and dishes already shown.
2. Score: `w1*cosine(want_vec, dish_vec) + w2*preferred_match + w3*long_term + w4*novelty`. Cosine is 0 with no want vector. `preferred_match` is the fraction of session preferred tags the dish has. `long_term` sums Profile tag and restaurant weights, scaled. `novelty` is wired but constant until M4 adds orders (no order endpoint exists yet). Weights are named constants, tuned in M6. Ties break by dish id, so results are deterministic.
3. Take the best eligible dish of each restaurant first, up to 10, then fill the list up to 10 with the next-best eligible dishes. Return it in score order (ties by dish id). One menu cannot crowd out other restaurants while there are enough restaurants, and with few restaurants the list is still full.

**Pick and validate** (`validate.py`). `validate_picks(candidates, picks, shown, count)` returns an ordered list that: uses only IDs from the shortlist, drops duplicates and unknown IDs, drops anything in `shown`, stops at `count`. It first takes at most one dish per restaurant; only if that gives fewer than `count`, it adds more dishes from the same restaurants, in pick order, with every other check unchanged. It re-checks exclusions against the same context rather than trusting the shortlist. M2's picker is "score order": the first `count` candidates through the same validator. The validator is the function the property test attacks with garbage picks; M3's LLM output goes through it unchanged. `count` is 2 for a session's first set and 3 afterwards (the spec's 2, then 3-4; 4 is M4's call). Fewer are returned only if fewer eligible dishes remain; none left gives `exhausted: true` and a message.

**Suggestion fields.** `id`, `name`, `restaurant_id`, `restaurant_name`, `price`, `description`, `tags`, `reason`, `score`. `reason` is a fixed template from the dish's own tags and the session (for example "Italian, light, matches your favorites"), replaced by LLM text in M3. Photo fields are not in the snapshot (D47), so the UI (M5) fetches them from Catalog `GET /dishes/{id}`.

**Persistence** (`recommender` schema, Alembic `0001`): `session(id uuid pk, user_id, want_vec real[] null, required_tags text[], excluded_tags text[], preferred_tags text[], shown_dish_ids int[], status, created_at)` and `session_event(id, session_id, type, payload jsonb, created_at)`. Shown ids update in the same transaction that returns the suggestions. M2 records one event type, `suggestions`, per set shown (spec §8 gets that row; thumb and answer types stay for M4).

**Errors.** Existing RFC 9457 helpers. Profile or Catalog unreachable, timeouts (2 s per call, setting), non-2xx, or bad JSON give `UNAVAILABLE` (503). Database errors keep the current 500 behaviour (the 503 mapping is an M7 item).

**Config.** `CATALOG_URL` (default `http://localhost:8001`), `PROFILE_URL` (default `http://localhost:8002`), `DATABASE_URL`, TTLs, timeouts. The README run line for the Recommender gains `--env-file ../../.env`.

## Tests

1. **First commit: the property test** (`hypothesis`): random small catalogs, random exclusions and session tags, a picker that returns banned, unknown, duplicate, shown and non-shortlist IDs. Asserts every rule above on the validated output. It fails against a stub first, then passes once the pipeline exists.
2. Unit: filter cases one by one, scoring order and tie-break, want vector math, validator edge cases, tag encoding.
3. API: sessions and suggestions with fake clients (`httpx.MockTransport` answering with the real response shapes), `UNAVAILABLE` for each failure mode, stale-index behaviour, no repeats across calls, `exhausted`. Throwaway schemas plus the real-schema fingerprint guard.
4. Benchmark (`pytest-benchmark`, run separately, not in CI): 10,000 synthetic dishes, assert under 100 ms median.

## Calls I made (check these)

- Langfuse: M2 adds only a tiny tracer interface with a no-op default and a span around search. The SDK dependency waits for M3, the first LLM call. The plan line "Langfuse client wired in" is therefore met in shape, not with the real SDK. Overrule if you want the SDK now.
- Required tags are ANDed; excluded tags are ORed; across groups and within a group alike.
- Stale-index tolerance (300 s refresh, 900 s max) and the 2/3 suggestion counts.
- Novelty constant until M4; photos fetched by the UI from Catalog.
- New `suggestions` session-event type, added to spec §8 together with a decision record D50.

## Left to the builder

Exact weight values, the reason-template wording, the tag-column encoding, module-internal naming, the index refresh locking (single refresh at a time), and fixture shapes.
