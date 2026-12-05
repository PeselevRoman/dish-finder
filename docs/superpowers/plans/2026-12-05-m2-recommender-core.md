# M2 Recommender core Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Recommender returns eligible, ranked dishes for a session with no LLM: `POST /sessions` and `POST /sessions/{id}/suggestions`, with the constraint guarantee proven by a property test.

**Architecture:** A NumPy index (dishes x tags boolean matrix, normalized embeddings) built from Catalog's `/snapshot`, loaded lazily and refreshed by age. Pure functions filter and score; one validator (`validate_picks`) is the only gate between any picker and the user. Sessions persist in the `recommender` schema. Profile is fetched on every suggestions request.

**Tech Stack:** Python 3.12, FastAPI, NumPy, httpx, SQLAlchemy 2 (sync) + psycopg3, Alembic, pytest, hypothesis, pytest-benchmark, ruff, uv.

**Spec:** `docs/superpowers/specs/2026-12-05-m2-recommender-core-design.md` (approved 2026-12-05). Also `docs/spec.md` §4, §5, NFR1, NFR3, NFR6 and `docs/decisions.md` (D38, D44, D48).

## Global Constraints

- Local first (D38): no Docker, no AWS, no LLM, no Bedrock. Tests never call real external services and never start servers; Catalog and Profile are faked with `httpx.MockTransport` or plain fakes. Never read or print `.env`.
- Never touch the real `recommender`, `catalog` or `profile` schemas in tests: throwaway `t_*` schemas only (`dish_common.testing.temp_schema_engine`), plus a read-only fingerprint guard in the conftest. Do NOT run `alembic upgrade` against the real database; the controller does that with the user's approval.
- Migrations follow D48: every operation except `create_table` passes `schema=current_schema()` from `migrations/_schema.py` (copy the Profile service's file, set `DEFAULT_SCHEMA = "recommender"`), and `env.py` carries the same guard.
- Errors are RFC 9457 `application/problem+json` via `dish_common` (`UnavailableError`, `NotFoundError`; validation errors become `VALIDATION`). No new error codes.
- Fail closed: if Profile or Catalog cannot be reached, answers badly, or the index is older than the max-stale limit, raise `UnavailableError`. Never serve without the exclusions applied.
- Exclusion logic exists in exactly one place: `filter_mask` in `app/search.py`. `validate_picks` re-uses it.
- Tag strings are `"group:value"` (group in `dish_common.vocabulary.TagGroup`, value in `GROUP_ENUMS[group]`).
- Ruff: line length 100, `ruff check .` and `ruff format --check .` clean. Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- Defaults: `CATALOG_URL=http://localhost:8001`, `PROFILE_URL=http://localhost:8002`, HTTP timeout 2.0 s, `INDEX_TTL_SECONDS=300`, `INDEX_MAX_STALE_SECONDS=900`, top-N candidates 10, suggestion count 2 for a session's first set and 3 after.
- Run commands from `services/recommender` with `uv run --env-file ../../.env pytest -q`.

## Review Focus

Most likely to bite first. Each has a test in the task named in brackets.

1. Favorites that are not in the index (unpublished or deleted dish): want vector uses only the ones found; none found means no want vector, not an error. [Task 7]
2. Profile bans naming ids or ingredients that no dish has: ignored silently, nothing else gets removed. [Task 4]
3. Empty catalog (zero dishes, `dimensions` null): suggestions answer `exhausted: true`, no crash. [Task 3, Task 8]
4. A valid session tag carried by no dish: a required one yields `exhausted`; an excluded one changes nothing. [Task 4]
5. A stored `want_vec` whose length differs from the current index dimensions (catalog re-embedded): ignored with a log line, never a shape error. [Task 7]

---

## File structure

`services/recommender/`: `app/{settings,tracing,domain,tags,index,search,validate,suggest,clients,provider,context,reason,models,schemas,routes,deps,main}.py`, `migrations/{env.py,_schema.py,versions/0001_init.py}`, `alembic.ini`, `tests/` (mirrors the modules, plus `conftest.py`, `test_property.py`, `test_benchmark.py`).

---

### Task 1: Branch, dependencies, settings, tracer

**Files:**
- Modify: `services/recommender/pyproject.toml`, `services/recommender/uv.lock`
- Create: `app/settings.py`, `app/tracing.py`, `tests/test_settings.py`, `tests/test_tracing.py`

**Interfaces:**
- Produces: `Settings` (pydantic-settings, fields `catalog_url: str`, `profile_url: str`, `http_timeout: float`, `index_ttl_seconds: float`, `index_max_stale_seconds: float`) and `get_settings() -> Settings` (cached). `Tracer` protocol with `span(name: str, **attrs) -> ContextManager[None]`, `NoopTracer`, `get_tracer() -> Tracer`.

- [ ] **Step 1:** Fetch and branch: `git fetch origin && git switch -c feat/m2-recommender-core origin/main`. First check `git log origin/main --oneline | head` contains the M1 merge (`Merge pull request #4`) and the CI commit `dfabd3e` content (`grep -n "ruff format" .github/workflows/ci.yml`); if not, STOP and report (the user must merge the open CI pull request first). The untracked design doc and this plan carry over.
- [ ] **Step 2:** Add runtime deps `numpy>=2`, `httpx>=0.27`, `sqlalchemy` comes from dish-common, `alembic>=1.13`; dev deps `hypothesis>=6`, `pytest-benchmark>=4` (`uv add ...`, `uv add --dev ...`, commit the updated `uv.lock`). Pytest config: add `addopts = "--benchmark-skip"` in `[tool.pytest.ini_options]` so the benchmark test is skipped by default and CI stays fast.
- [ ] **Step 3:** Tests: `test_settings_defaults` asserts the Global Constraints defaults; `test_settings_read_env` (monkeypatch `CATALOG_URL`, clear the cache); `test_noop_tracer_span_is_a_context_manager_and_swallows_nothing` (an exception inside the span propagates). Run, see them fail.
- [ ] **Step 4:** Implement `settings.py` and `tracing.py` as specified (the tracer is an interface plus a no-op only; no Langfuse import anywhere, decided 2026-12-05).
- [ ] **Step 5:** Verify `uv run --env-file ../../.env pytest -q` and `uv run ruff check . && uv run ruff format --check .` pass. Commit `chore(recommender): dependencies, settings, no-op tracer` with the design doc and this plan included in the commit.

### Task 2: Domain types and the property test (written first)

**Files:**
- Create: `app/domain.py`, `app/tags.py`, `app/suggest.py` (stub), `tests/test_property.py`

**Interfaces:**
- Produces in `domain.py` (frozen dataclasses): `Exclusions(banned_restaurants: frozenset[int], banned_dishes: frozenset[int], hated_ingredients: frozenset[str])`, `SessionTags(required: frozenset[str], excluded: frozenset[str], preferred: frozenset[str])`, `LongTerm(tag_weights: Mapping[str, float], restaurant_weights: Mapping[int, float])`, `Context(exclusions, session_tags, long_term, want_vec: np.ndarray | None, shown: frozenset[int])`, `Candidate(dish_id: int, restaurant_id: int, score: float)`.
- Produces in `tags.py`: `tag(group: str, value: str) -> str` returning `"group:value"`; `parse_tag(raw: str) -> str` returning the normalized string or raising `ValueError` for a bad format, unknown group or value outside the vocabulary.
- Produces in `suggest.py` (stub raising `NotImplementedError`, implemented in Task 5): `pick_suggestions(index: CatalogIndex, ctx: Context, count: int, picker: Callable[[Sequence[Candidate]], Sequence[int]] | None = None) -> list[Candidate]`.
- Consumes (defined in Task 3): `CatalogIndex`. For this task create only a minimal `app/index.py` stub class `CatalogIndex` with the constructor signature from Task 3, so the test imports.

- [ ] **Step 1:** Write `tests/test_tags.py` (`parse_tag("cuisine:italian") == "cuisine:italian"`; bad cases raise `ValueError`: `"italian"`, `"cuisine:klingon"`, `"flavour:savory"`, `""`) and implement `tags.py`.
- [ ] **Step 2:** Write `tests/test_property.py` with `hypothesis`, marked `@pytest.mark.xfail(strict=True, reason="pipeline lands in task 5", raises=NotImplementedError)` for now. Strategy: a random small catalog (1 to 40 dishes, 1 to 8 restaurants, random tags from a small pool of real vocabulary tags, random unit embeddings of dimension 8), random exclusions (banned restaurants and dishes, hated ingredients, some ids that do not exist), random session required/excluded/preferred tags, a random `shown` set, and a hostile picker returning a random mix of: banned dish ids, unknown ids, duplicates, shown ids, ids outside the shortlist, valid ids. Properties asserted on `pick_suggestions(...)` output: (a) no banned restaurant, no banned dish, no dish with a hated ingredient tag; (b) every required tag present, no excluded tag present; (c) none in `shown`; (d) ids unique and at most one dish per restaurant; (e) length at most `count`; (f) every id is in the unfiltered `search` shortlist; (g) if any eligible dish exists, the result is not empty (the fallback top-up works). Build the `CatalogIndex` in the test through `CatalogIndex.from_snapshot` once Task 3 exists; until then the test file builds a snapshot dict with the helper `make_snapshot(dishes)` in `tests/helpers.py` (shape of Catalog's `/snapshot`: `version`, `embedding_model`, `dimensions`, `dishes[{id, restaurant_id, name, description, price, restaurant_name, tags: {group: [values]}, embedding}]`).
- [ ] **Step 3:** Run it: expect XFAIL (not an error). Commit `test(recommender): property test for the constraint guarantee (xfail until the pipeline lands)`.

### Task 3: The index

**Files:**
- Modify: `app/index.py`
- Test: `tests/test_index.py`

**Interfaces:**
- Produces: `CatalogIndex` with attributes `version: str`, `embedding_model: str | None`, `dimensions: int | None`, `dish_ids: np.ndarray` (int64, sorted), `restaurant_ids: np.ndarray` (int64), `embeddings: np.ndarray` (float32, shape `(N, D)`, rows L2-normalized, zero vectors stay zero), `tags: np.ndarray` (bool, shape `(N, T)`), `tag_columns: dict[str, int]`, `meta: dict[int, DishMeta]`; `DishMeta` dataclass `(name, description, restaurant_name, price, tags: dict[str, list[str]])`. Classmethod `CatalogIndex.from_snapshot(payload: dict) -> CatalogIndex` (validates with a pydantic model mirroring Catalog's `Snapshot`; raises `ValueError` on malformed input). Methods `row_of(dish_id: int) -> int | None`, `tag_column(tag: str) -> int | None`, `size -> int`.

- [ ] **Step 1:** Tests: `test_from_snapshot_shapes_and_normalization`; `test_tag_matrix_marks_exactly_the_dish_tags`; `test_unknown_tag_has_no_column`; `test_empty_snapshot_builds_an_empty_index` (zero dishes, `dimensions=None`: `size == 0`, embeddings shape `(0, 0)`); `test_malformed_snapshot_raises_value_error` (missing field, ragged embedding lengths).
- [ ] **Step 2:** Run, see them fail. Implement. Tag columns come only from tags present in the snapshot.
- [ ] **Step 3:** Pass, ruff clean. Commit `feat(recommender): NumPy catalog index`.

### Task 4: Filter and score

**Files:**
- Create: `app/search.py`
- Test: `tests/test_search.py`

**Interfaces:**
- Consumes: `CatalogIndex`, `Context`, `Candidate`.
- Produces: `filter_mask(index: CatalogIndex, ctx: Context) -> np.ndarray` (bool, length N, True means eligible); `score_all(index, ctx) -> np.ndarray` (float64, length N); `search(index, ctx, limit: int = 10) -> list[Candidate]` (eligible only, descending score, ties by ascending dish id); constants `W_COSINE = 1.0`, `W_PREFERRED = 0.5`, `W_LONG_TERM = 0.3`, `W_NOVELTY = 0.0`.

- [ ] **Step 1:** Tests, each with a tiny hand-made index: one test per filter rule (banned restaurant, banned dish, hated ingredient via `ingredient:<name>` tag, session excluded, session required AND semantics, already shown); `test_stale_ban_ids_and_unknown_ingredient_are_ignored` (Review Focus 2: removes nothing else); `test_required_tag_on_no_dish_leaves_nothing_and_excluded_one_changes_nothing` (Review Focus 4); `test_cosine_orders_by_want_vector`; `test_no_want_vector_scores_by_tags_and_long_term_only`; `test_preferred_fraction_raises_score`; `test_long_term_weights_raise_score_and_stay_bounded`; `test_ties_break_by_dish_id`; `test_search_returns_at_most_limit`.
- [ ] **Step 2:** Run, see them fail. Implement vectorized with the boolean tag matrix: the preferred fraction is `matched / len(preferred)`, the long-term term is a bounded monotonic function of the summed weights (such as `x / (1 + x)`), cosine is 0 without a want vector.
- [ ] **Step 3:** Pass, ruff clean. Commit `feat(recommender): filter and score`.

### Task 5: Validator and pipeline (the property test goes green)

**Files:**
- Create: `app/validate.py`; Modify: `app/suggest.py`, `tests/test_property.py`
- Test: `tests/test_validate.py`

**Interfaces:**
- Produces: `validate_picks(index, ctx, candidates: Sequence[Candidate], picks: Sequence[int], count: int) -> list[Candidate]`: keeps picks in order that are in `candidates`, unique, still eligible under `filter_mask(index, ctx)`, not in `ctx.shown`, at most one per restaurant, up to `count`. `score_order_picks(candidates: Sequence[Candidate]) -> list[int]`. `pick_suggestions(...)` (implemented here): `candidates = search(index, ctx, 10)`; `picks = picker(candidates)` followed by `score_order_picks(candidates)` as top-up; return `validate_picks(index, ctx, candidates, picks, count)`. A picker that raises is treated as returning nothing (logged).

- [ ] **Step 1:** Tests in `test_validate.py`: unknown id dropped; duplicate dropped; non-shortlist id dropped; shown id dropped; banned id dropped even if it is in the shortlist (build the shortlist by hand to prove the re-check); second dish of one restaurant dropped; `count` respected; order preserved; picker that raises falls back to score order.
- [ ] **Step 2:** Run, fail. Implement `validate.py` and `pick_suggestions`.
- [ ] **Step 3:** Remove the `xfail` marker from `test_property.py`; run it with `--hypothesis-seed=0` and again unseeded: passes. Commit `feat(recommender): validator and score-order pipeline`.

### Task 6: HTTP clients and the index provider

**Files:**
- Create: `app/clients.py`, `app/provider.py`
- Test: `tests/test_clients.py`, `tests/test_provider.py`

**Interfaces:**
- Produces in `clients.py`: `ProfileData` pydantic model `(favorites: list[int], hard_prefs: list[{type: str, value: str}], preferables: list[{type: str, value: str, weight: float}])`; `CatalogClient(base_url: str, timeout: float, transport: httpx.BaseTransport | None = None)` with `snapshot() -> dict`; `ProfileClient(...)` with `profile() -> ProfileData`. Any connection error, timeout, non-2xx status or invalid JSON/shape raises `dish_common.UnavailableError`.
- Produces in `provider.py`: `IndexProvider(client: CatalogClient, ttl: float, max_stale: float, clock: Callable[[], float] = time.monotonic)` with `get() -> CatalogIndex`: first call loads (failure raises `UnavailableError`); within `ttl` returns the cached index; after `ttl` tries to refresh, rebuilding only when the snapshot `version` changed; if the refresh fails keeps the old index until it is `max_stale` old, then raises `UnavailableError`. A lock allows one refresh at a time.

- [ ] **Step 1:** Client tests with `httpx.MockTransport`: success parses; each of connect error, timeout, 500, 404, non-JSON, wrong shape gives `UnavailableError`. Provider tests with a fake client and fake clock: lazy first load; cached within ttl (client called once); refresh after ttl with an unchanged version keeps the same object; changed version swaps; refresh failure inside max_stale serves the old index; failure beyond max_stale raises; first-load failure raises and a later success recovers.
- [ ] **Step 2:** Run, fail. Implement.
- [ ] **Step 3:** Pass, ruff clean. Commit `feat(recommender): catalog and profile clients, index provider`.

### Task 7: Context building and reasons

**Files:**
- Create: `app/context.py`, `app/reason.py`
- Test: `tests/test_context.py`, `tests/test_reason.py`

**Interfaces:**
- Produces: `want_vector(index: CatalogIndex, favorite_ids: Iterable[int]) -> np.ndarray | None` (normalized mean of the found favorites; `None` if none found or the index is empty); `build_context(index, profile: ProfileData, tags: SessionTags, want_vec: np.ndarray | None, shown: Iterable[int]) -> Context` (maps `banned_restaurant` and `banned_dish` values to ints, `hated_ingredient` to the set of names, `preferables` of type `tag` and `restaurant` to `LongTerm`; a stored `want_vec` whose length differs from `index.dimensions` becomes `None` with a log line; non-numeric ban values are skipped with a log line); `reason_for(meta: DishMeta, ctx: Context, has_want: bool) -> str`.

- [ ] **Step 1:** Tests: `test_want_vector_uses_only_favorites_in_the_index` and `test_no_favorites_found_gives_none` (Review Focus 1); `test_empty_index_gives_none`; `test_stored_want_vec_with_wrong_dimension_is_ignored` (Review Focus 5); `test_build_context_maps_every_profile_field`; `test_bad_ban_value_is_skipped`; reasons: non-empty, built only from the dish's own tags (cuisine and dish type when present, capitalized) and the phrase "similar to your favorites" appears only when `has_want` is true.
- [ ] **Step 2:** Run, fail. Implement. Commit `feat(recommender): context building and reason templates`.

### Task 8: Sessions, migration and the API

**Files:**
- Create: `app/models.py`, `app/schemas.py`, `app/routes.py`, `app/deps.py`, `alembic.ini`, `migrations/{env.py,_schema.py,versions/0001_init.py}`, `tests/conftest.py`, `tests/test_migration.py`, `tests/test_api.py`
- Modify: `app/main.py`

**Interfaces:**
- `models.py`: `SCHEMA = "recommender"`, `Base` (metadata schema), `SessionRow` table `session` (`id` UUID pk, `user_id` int, `want_vec` REAL[] null, `required_tags`/`excluded_tags`/`preferred_tags` TEXT[] default `{}`, `shown_dish_ids` INTEGER[] default `{}`, `status` text default `'active'`, `created_at` timestamptz), `SessionEvent` table `session_event` (`id` serial, `session_id` UUID, `type` text, `payload` JSONB, `created_at`). No foreign key to other services; the event may reference the session in the same schema.
- `schemas.py`: `SessionCreate(required_tags: list[str] = [], excluded_tags: list[str] = [], preferred_tags: list[str] = [])` (each tag through `parse_tag`; a tag in both required and excluded is a validation error), `SessionOut(id: UUID, required_tags, excluded_tags, preferred_tags, status: str)`, `SuggestionOut(id, name, restaurant_id, restaurant_name, price, description, tags, reason, score)`, `SuggestionsOut(suggestions: list[SuggestionOut], exhausted: bool, message: str | None)`.
- `deps.py`: `get_db() -> Iterator[Session]`, `get_index_provider() -> IndexProvider`, `get_profile_client() -> ProfileClient` (all overridable through `app.dependency_overrides`; real ones built from `get_settings()` and cached). Routes: `POST /sessions` returns 201; `POST /sessions/{session_id}/suggestions` (path type `UUID`).
- `POST /sessions`: fetch Profile (UnavailableError if down), get the index, compute `want_vector` from favorites, store the row. `suggestions`: load the row with `SELECT ... FOR UPDATE` (missing gives `NotFoundError`), fetch Profile, get the index, `build_context`, `count = 2 if not shown else 3`, `pick_suggestions(..., count)`; in one transaction append the shown ids and a `session_event` of type `suggestions` with payload `{"dish_ids": [...]}`; when nothing is returned answer `exhausted: true` and a message ("No more dishes match right now."), and write no event. Wrap `search` in `get_tracer().span("search_dishes")`.
- Migration `0001`: the two tables via `op.create_table` (no ALTER operations).

- [ ] **Step 1:** Create the migration scaffolding by copying Profile's (`alembic.ini`, `migrations/env.py`, `migrations/_schema.py` with `DEFAULT_SCHEMA = "recommender"` and the message text adjusted). Write `tests/conftest.py` like Profile's, with: the `DATABASE_URL` usage error, a `temp_engine` fixture over `Base.metadata`, the session-scoped fingerprint guard calling `schema_fingerprint(engine, ("catalog", "profile", "recommender"))`, and an `api` fixture that overrides the three dependencies with fakes (a fake `ProfileClient` returning a configurable `ProfileData`, an `IndexProvider` over a fake client returning a configurable snapshot built by `tests/helpers.make_snapshot`, `get_db` bound to `temp_engine`).
- [ ] **Step 2:** `tests/test_migration.py`: running `alembic upgrade head` with `-x schema=<temp>` creates both tables in the temp schema and leaves the real schemas untouched; a revision naming the real schema is refused by the guard (mirror Catalog's `tests/test_migration_guard.py` pattern, copying its style).
- [ ] **Step 3:** `tests/test_api.py`: `test_create_session_returns_201_and_stores_tags`; `test_tag_outside_vocabulary_is_validation_error`; `test_tag_in_required_and_excluded_is_validation_error`; `test_unknown_session_is_not_found`; `test_non_uuid_session_id_is_validation_error`; `test_first_set_has_two_and_later_sets_three`; `test_no_dish_repeats_across_calls_until_exhausted` (call repeatedly, all ids unique, ends `exhausted: true`); `test_banned_dish_added_in_profile_applies_on_the_next_call` (the fake profile changes between calls); `test_session_excluded_and_required_tags_are_respected`; `test_empty_catalog_is_exhausted_not_an_error` (Review Focus 3); `test_profile_down_is_503_unavailable` and `test_catalog_down_is_503_unavailable` (check `application/problem+json` and `code == "UNAVAILABLE"`, and that nothing was written to the session); `test_one_event_written_per_nonempty_set`.
- [ ] **Step 4:** Run, fail. Implement models, schemas, routes, deps and the `main.py` wiring (`app.include_router`).
- [ ] **Step 5:** Full suite and ruff pass. Commit `feat(recommender): sessions, migration and suggestion endpoints`.

### Task 9: Benchmark

**Files:**
- Create: `tests/test_benchmark.py`

- [ ] **Step 1:** `test_search_on_10k_dishes_under_100ms` using the `benchmark` fixture: a synthetic 10,000-dish index (dimension 1024, about 8 random tags per dish, built directly from arrays or through `make_snapshot`), a context with a want vector, some exclusions and session tags, calling `search(index, ctx, 10)`; assert the median is below 0.1 s. It is skipped by default (`--benchmark-skip` from Task 1); run it with `uv run --env-file ../../.env pytest tests/test_benchmark.py --benchmark-only -q`.
- [ ] **Step 2:** Run it once and record the median in the commit message. If it is over the limit, fix `search.py`/`filter_mask` (vectorize, avoid Python loops over dishes) before committing. Commit `test(recommender): 10k-dish retrieval benchmark`.

### Task 10: Docs, config and CI check

**Files:** `docs/decisions.md` (D50), `docs/spec.md` (§8 row, the `suggestions` event), `docs/plan.md` (M2 checkboxes and status), `README.md`, `.env.example`

- [ ] **Step 1:** D50: the Recommender core (index in memory, one validator, lazy load with stale limit, tags accepted at session creation, Langfuse SDK deferred to M3, novelty constant until M4). Spec §8: the `suggestions` event type. Plan: tick the M2 items that are done, note "Langfuse client: tracer interface only, SDK in M3". M7 compose line: add that the Recommender needs `DATABASE_URL`, `CATALOG_URL` and `PROFILE_URL` too.
- [ ] **Step 2:** README: the Recommender run line becomes `cd services/recommender && uv run --env-file ../../.env uvicorn app.main:app --port 8003`; add `cd services/recommender && uv run --env-file ../../.env alembic upgrade head` to the migrations block; add the benchmark command; add the Recommender to the "tests per project" note. `.env.example`: commented `CATALOG_URL`, `PROFILE_URL` lines with the defaults.
- [ ] **Step 3:** Verify: every README command refers to something that exists; `git diff --stat` shows only docs and config here; the full Recommender suite plus `ruff check` and `ruff format --check` pass; `.github/workflows/ci.yml` needs no change (the Recommender job already has the database and `init.sql`). Commit `docs: M2 recommender core (D50)`.

### Controller steps after the tasks (not for implementers)

With the user's confirmation for each: apply `alembic upgrade head` for the Recommender on the real database; start Catalog, Profile and Recommender and hand-test `POST /api/recommender/sessions` and `.../suggestions` through the web proxy (note: the proxy allow-list already covers `recommender`); whole-branch review; push and open the PR.
