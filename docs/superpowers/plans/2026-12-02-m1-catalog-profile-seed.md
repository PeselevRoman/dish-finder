# M1: Catalog, Profile and Seed Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Catalog and Profile services backed by the local PostgreSQL, plus a seed that loads ~1,000 tagged, embedded dishes from MenuVision, all running locally with **no API keys**.

**Architecture:** Shared pieces go in `libs/common` (tag vocabulary, DB helpers) and a new `libs/embeddings` (embedding provider interface). Catalog and Profile use SQLAlchemy 2 (sync) + psycopg 3 + Alembic, each in its own schema. The seed lives inside the Catalog service (`services/catalog/app/seed/`, run as `python -m app.seed`) and is a pipeline of pure, tested transforms. Dish enrichment uses keyword rules by default; the LLM and Unsplash steps are optional later providers.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, psycopg 3, Alembic, pyarrow, httpx, fastembed (ONNX, model `BAAI/bge-small-en-v1.5`), pytest.

**Spec:** `docs/spec.md` §5 (vocabulary, seed data), §8 (data model); `docs/decisions.md` D21–D24, D38, D39; milestone M1 in `docs/plan.md`. Branch `feat/m1-catalog-profile`, created from `feat/m0-skeleton` (M0 is not merged yet).

## Global Constraints

- Embeddings: model ID `BAAI/bge-small-en-v1.5`, 384 dimensions, L2-normalized; the model ID is stored with every vector. English only.
- Each service reads and writes only its own schema (`catalog`, `profile`). Cross-service references are plain IDs with no foreign keys.
- Tag vocabulary is closed (Pydantic enums); anything outside it is rejected, never stored.
- Errors: RFC 9457 `application/problem+json` with `VALIDATION`, `NOT_FOUND`, `CONFLICT`, `UNAVAILABLE`.
- Tests never call real external services: no model download, no LLM, no Unsplash, no Hugging Face. Embeddings use the fake provider.
- Secrets and `DATABASE_URL` come from the environment (`.env` locally, passed with `uv run --env-file ../../.env`).
- Seed determinism: `random.Random(42)`; the same input gives the same output.
- Prices in ILS whole shekels: budget 25–45, mid 46–75, premium 76–120.
- Ask before starting any server or process the user hasn't approved.

## Calls to review (mine, not yet approved)

1. **Vocabulary extensions** (the dataset has values the spec lacks): `diet` adds `halal`, `dairy_free`, `nut_free`; `spice` adds `very_hot` (spec: none, mild, medium, hot); `flavor` becomes savory, sweet, sour, umami, smoky, herby, rich with dataset `tangy`→`sour` and `spicy`→`savory` (heat is in `spice`); `cuisine` is the dataset's 20 cuisines (the spec's `middle_eastern` is dropped: no dish would carry it); `dish_type` is the 19 values in Task 1.
2. **Ingredient vocabulary** = normalized ingredients that appear in at least 15 dishes of the full 10,037. Rarer ones are dropped (a missing tag never means "absent").
3. **fastembed instead of sentence-transformers** for `bge-small-en-v1.5`: same model, ONNX runtime, avoids a ~2 GB PyTorch install. D39 is amended.
4. **Seed inside the Catalog service**, not `scripts/seed/`, so it reuses the Catalog models. Heavy seed dependencies live in a `seed` dependency group, not in the runtime image.
5. **Sampling:** 50 dishes per cuisine (1,000 total); 50 restaurants: the 10 largest cuisines get 3, the other 10 get 2. Dish IDs = MenuVision `dish_id` (stable across reseeds).
6. **Enrichment by keyword rules** (temperature, weight, dish_type). Unmatched `dish_type` → `other`; unmatched `weight` → no tag; temperature defaults to `hot_dish`.
7. **Photos stay empty** (`photo_url`/`photo_credit` NULL) until an Unsplash key exists. The plan's M1 "with photos" is deferred; M5 must show a placeholder.
8. **Tests use temporary schemas** in the same local database (the role can't create databases), isolated with SQLAlchemy's `schema_translate_map`.

## Review Focus

1. **Ingredient normalization:** `onion`/`onions`, `Cilantro `/`cilantro` collapse to one tag; an ingredient outside the vocabulary is dropped, never invented. Task 1, Task 6.
2. **Seed idempotency:** running the seed twice gives identical IDs and counts with no duplicates, and existing Profile favorites keep pointing at the same dishes. Task 7.
3. **Profile edge cases:** reset is idempotent and recreates the demo user; a duplicate hard preference returns `CONFLICT`; a `hated_ingredient` outside the vocabulary returns `VALIDATION`. Task 5.
4. **Snapshot integrity:** only published dishes; one `embedding_model`; every vector has 384 dimensions; an empty catalog returns an empty list, not an error. Task 4.
5. **Dirty dataset rows:** dietary tags `none` (10 rows), empty or padded ingredient strings, unknown flavor values. Task 6.

## Task 1: Shared vocabulary

**Files:**
- Create: `libs/common/src/dish_common/vocabulary.py`, `libs/common/src/dish_common/data/ingredients.json`, `libs/common/tests/test_vocabulary.py`

**Interfaces:**
- Produces (all `StrEnum`): `Cuisine`, `Diet`, `Spice`, `Temperature`, `Weight`, `Flavor`, `Price`, `DishType`, `Ingredient`; `TagGroup` (members `cuisine, diet, spice, temperature, weight, flavor, price, dish_type, ingredient`); `GROUP_ENUMS: dict[TagGroup, type[StrEnum]]`.
- Produces: `normalize_ingredient(raw: str) -> str | None`: lowercase, trim, collapse spaces, singularize a plural (`onions`→`onion`, `tomatoes`→`tomato`), apply a small synonym map, then return it only if it is in `Ingredient`, else `None`.
- `Ingredient` is built from `data/ingredients.json` (a sorted list of names) with `StrEnum("Ingredient", ...)`. The file starts with the spec's examples (cilantro, mushroom, pork, peanut, onion, garlic, tomato, chicken, beef, lamb); Task 6 regenerates it.
- Enum values: Cuisine = mexican, indian, chinese, israeli, thai, american, persian, turkish, italian, georgian, peruvian, ethiopian, japanese, greek, lebanese, spanish, korean, french, vietnamese, moroccan. Diet = vegetarian, vegan, gluten_free, kosher, halal, dairy_free, nut_free. Spice = none, mild, medium, hot, very_hot. Temperature = hot_dish, cold_dish. Weight = light, heavy. Flavor = savory, sweet, sour, umami, smoky, herby, rich. Price = budget, mid, premium. DishType = pizza, pasta, salad, soup, burger, sandwich, wrap, noodles, rice_dish, curry, stew, grilled_meat, seafood, dumplings, bread, appetizer, dessert, breakfast, other.

- [ ] **Step 1: Write failing tests** in `test_vocabulary.py`: `test_group_enums_cover_every_group`; `test_normalize_collapses_plural_and_case` (`" Onions "`→`"onion"`, `"tomatoes"`→`"tomato"`); `test_normalize_unknown_ingredient_returns_none` (`"dragonfruit foam"`→`None`); `test_pydantic_rejects_value_outside_vocabulary` (a model with a `Spice` field rejects `"scorching"`, accepts `"very_hot"`).
- [ ] **Step 2: Run to verify failure:** `cd libs/common && uv run pytest tests/test_vocabulary.py -q` → FAIL (import error).
- [ ] **Step 3: Implement** the module and the starter JSON as specified above.
- [ ] **Step 4: Verify:** same command → PASS; `uv run ruff check .` clean.
- [ ] **Step 5: Commit:** `git add libs/common && git commit -m "feat(common): closed tag vocabulary and ingredient normalization"` (with the Co-Authored-By line).

## Task 2: Embedding provider

**Files:**
- Create: `libs/embeddings/pyproject.toml` (package `dish-embeddings`, optional extra `fastembed`, dev deps like `libs/common`), `libs/embeddings/src/dish_embeddings/__init__.py`, `provider.py`, `fake.py`, `fastembed_provider.py`, `libs/embeddings/tests/test_embeddings.py`

**Interfaces:**
- Produces: `class EmbeddingProvider(Protocol)` with `model_id: str`, `dimensions: int`, `embed_documents(self, texts: list[str]) -> list[list[float]]`, `embed_query(self, text: str) -> list[float]`.
- Produces: `FakeEmbeddingProvider(dimensions: int = 384)`: deterministic hash-based unit vectors, `model_id = "fake-hash-v1"`; same text → same vector.
- Produces: `FastEmbedProvider()`: wraps `fastembed.TextEmbedding("BAAI/bge-small-en-v1.5")`; `embed_query` uses fastembed's query embedding; `model_id = "BAAI/bge-small-en-v1.5"`, `dimensions = 384`. Imports `fastembed` lazily inside `__init__`.

- [ ] **Step 1: Write failing tests:** `test_fake_is_deterministic`, `test_fake_vectors_are_unit_length_with_requested_dimensions`, `test_fake_different_texts_differ`, `test_fastembed_provider_declares_model_and_dimensions` (checks only the two attributes, never downloads).
- [ ] **Step 2: Run to verify failure:** `cd libs/embeddings && uv sync && uv run pytest -q` → FAIL.
- [ ] **Step 3: Implement** as specified.
- [ ] **Step 4: Verify:** tests PASS, ruff clean. A real-model test marked `@pytest.mark.slow` (deselected by default via `addopts = "-m 'not slow'"`) embeds two sentences and asserts 384 dimensions and cosine(similar) > cosine(unrelated); it only runs when the user asks.
- [ ] **Step 5: Commit:** `feat(embeddings): provider interface, fake and fastembed providers`.

## Task 3: Database layer and Catalog schema

**Files:**
- Modify: `libs/common/pyproject.toml` (add `sqlalchemy>=2.0`, `psycopg[binary]>=3.2`), `services/catalog/pyproject.toml` (add `alembic>=1.13`)
- Create: `libs/common/src/dish_common/db.py`, `libs/common/src/dish_common/testing.py`, `services/catalog/app/models.py`, `services/catalog/alembic.ini`, `services/catalog/migrations/env.py`, `services/catalog/migrations/versions/0001_init.py`, `services/catalog/tests/conftest.py`, `services/catalog/tests/test_models.py`

**Interfaces:**
- Produces in `db.py`: `database_url() -> str` (reads `DATABASE_URL`, raises `RuntimeError` with a clear message if unset); `make_engine(url: str | None = None) -> Engine`; `session_scope(engine) -> Iterator[Session]` (commit/rollback).
- Produces in `testing.py`: `temp_schema_engine(logical_schema: str, metadata: MetaData) -> Iterator[Engine]`: creates a throwaway schema `t_<random>`, sets `schema_translate_map={logical_schema: temp}`, runs `metadata.create_all`, drops the schema on exit.
- Produces in `models.py` (metadata schema `"catalog"`): `Restaurant(id, name, cuisine, active)`, `Dish(id, restaurant_id, name, description, price: Numeric(8,2), embedding: ARRAY(REAL), embedding_model, photo_url, photo_credit, published)`, `DishTag(dish_id, group, value)` with primary key `(dish_id, group, value)`. No cross-schema foreign keys; `Dish.restaurant_id` and `DishTag.dish_id` are FKs inside `catalog`.
- Migration `0001_init` creates the three tables in schema `catalog`; the Alembic version table lives in `catalog` too.

- [ ] **Step 1: Write failing tests** (`test_models.py`, using the `temp_schema_engine` fixture from `conftest.py`): `test_dish_roundtrip_keeps_embedding_and_price`, `test_dish_tag_primary_key_rejects_duplicates`, `test_migration_matches_models` (runs `alembic upgrade head` against a temp schema with `-x schema=<temp>` and checks the three tables exist with the model's columns).
- [ ] **Step 2: Run to verify failure:** `cd services/catalog && uv run --env-file ../../.env pytest tests/test_models.py -q` → FAIL.
- [ ] **Step 3: Implement** `db.py`, `testing.py`, `models.py`, Alembic config and `0001_init`. `env.py` takes the target schema from `-x schema=` (default `catalog`).
- [ ] **Step 4: Verify:** tests PASS; then apply for real: `uv run --env-file ../../.env alembic upgrade head` and confirm with `psql` that `catalog.dish`, `catalog.restaurant`, `catalog.dish_tag` exist. (Writes to the local database; confirm with the user first.)
- [ ] **Step 5: Commit:** `feat(catalog): SQLAlchemy models, Alembic migration and DB helpers`.

## Task 4: Catalog API

**Files:**
- Create: `services/catalog/app/routes.py`, `services/catalog/app/schemas.py`, `services/catalog/tests/test_api.py`
- Modify: `services/catalog/app/main.py` (include the router; the engine comes from a FastAPI dependency so tests can override it)

**Interfaces:**
- Consumes: `models.py`, `db.py` from Task 3.
- Produces endpoints: `GET /restaurants`, `GET /restaurants/{id}`, `GET /dishes?cuisine=&limit=&offset=` (default limit 50, max 200; published dishes only), `GET /dishes/{id}` (404 `NOT_FOUND` if missing or unpublished), `GET /snapshot`.
- `GET /snapshot` returns `{ "version": str, "embedding_model": str | null, "dimensions": int | null, "dishes": [ { id, restaurant_id, name, description, price, restaurant_name, tags: {group: [values]}, embedding: [float] } ] }`. `version` = SHA-256 of the published dish IDs, embedding model and a row count. Only published dishes with an embedding are included.
- Dependency: `get_session() -> Iterator[Session]` in `app/main.py`, overridable with `app.dependency_overrides`.

- [ ] **Step 1: Write failing tests** with a `temp_schema_engine`-backed client and a small inserted fixture (3 restaurants, 6 dishes, one unpublished): `test_list_dishes_excludes_unpublished`, `test_get_unpublished_dish_is_404_problem_json`, `test_list_dishes_filters_by_cuisine_and_paginates`, `test_snapshot_contains_only_published_dishes_with_embeddings`, `test_snapshot_has_one_model_and_consistent_dimensions` (all vectors length 384 and `dimensions == 384`), `test_snapshot_version_changes_when_a_dish_is_unpublished`, `test_snapshot_of_empty_catalog_is_empty_not_error` (`dishes == []`, `embedding_model is None`).
- [ ] **Step 2: Run to verify failure:** `cd services/catalog && uv run --env-file ../../.env pytest tests/test_api.py -q` → FAIL.
- [ ] **Step 3: Implement** routes and schemas as specified; reject an inconsistent embedding length with a 500-class `INTERNAL` problem via the shared handler (it must never reach clients silently).
- [ ] **Step 4: Verify:** all Catalog tests PASS; ruff clean.
- [ ] **Step 5: Commit:** `feat(catalog): restaurants, dishes and snapshot endpoints`.

## Task 5: Profile service

**Files:**
- Modify: `services/profile/pyproject.toml` (add `alembic`)
- Create: `services/profile/app/models.py`, `schemas.py`, `routes.py`, `services/profile/alembic.ini`, `services/profile/migrations/env.py`, `migrations/versions/0001_init.py`, `services/profile/tests/conftest.py`, `tests/test_profile_api.py`
- Modify: `services/profile/app/main.py`

**Interfaces:**
- Consumes: `db.py`, `testing.py`, `vocabulary.py` (`Ingredient`, `TagGroup`, `GROUP_ENUMS`).
- Models (schema `profile`): `DemoUser(id, created_at)`; `HardPref(id, user_id, type, value, source)` with unique `(user_id, type, value)`; `Preferable(id, user_id, type, value, weight)` with unique `(user_id, type, value)`; `Order(id, user_id, dish_id, created_at, mock)` (table only; endpoints in M4). `HardPref.type` ∈ `banned_restaurant | banned_dish | hated_ingredient`; `source` ∈ `onboarding | settings | feedback`; `Preferable.type` ∈ `dish | tag | restaurant`.
- Endpoints (single demo user, id 1, created by the migration): `GET /profile` → `{ favorites: [dish_id], hard_prefs: [...], preferables: [...] }`; `PUT /profile/favorites` body `{ dish_ids: [int] }` replaces the `dish` preferables with weight 1.0; `POST /profile/hard-prefs` body `{ type, value, source }` → 201; `DELETE /profile/hard-prefs/{id}` → 204; `POST /profile/reset` → 204 deletes hard prefs, preferables and orders, keeps/recreates user 1.
- Validation: `hated_ingredient` value must be in `Ingredient` (else 422 `VALIDATION`); a `tag` preferable value must be `"group:value"` valid in `GROUP_ENUMS` (else 422); duplicates → 409 `CONFLICT`; deleting an unknown id → 404 `NOT_FOUND`. `banned_restaurant` and `banned_dish` values are accepted as ID strings and not checked against Catalog (service boundary).

- [ ] **Step 1: Write failing tests:** `test_get_profile_returns_empty_demo_user`, `test_put_favorites_replaces_previous_favorites`, `test_add_hard_pref_then_list_then_delete`, `test_duplicate_hard_pref_is_conflict`, `test_hated_ingredient_outside_vocabulary_is_validation_error`, `test_tag_preferable_must_be_valid_group_value`, `test_delete_unknown_hard_pref_is_not_found`, `test_reset_clears_everything_and_is_idempotent` (call twice; the profile still loads), `test_reset_recreates_demo_user_if_missing`.
- [ ] **Step 2: Run to verify failure:** `cd services/profile && uv run --env-file ../../.env pytest -q` → FAIL.
- [ ] **Step 3: Implement** models, migration (creates the tables and inserts user 1), routes, and schemas.
- [ ] **Step 4: Verify:** tests PASS; ruff clean. Apply for real with `alembic upgrade head` (writes to the local database; confirm first).
- [ ] **Step 5: Commit:** `feat(profile): demo user, favorites, hard preferences and reset`.

## Task 6: Seed transforms (pure functions)

**Files:**
- Modify: `services/catalog/pyproject.toml` (dependency group `seed`: `pyarrow`, `httpx`, `dish-embeddings[fastembed]`; `[tool.uv.sources]` path for `dish-embeddings`)
- Create: `services/catalog/app/seed/__init__.py`, `rows.py`, `mapping.py`, `ingredients.py`, `enrich.py`, `restaurants.py`, `pricing.py`; tests `services/catalog/tests/seed/test_mapping.py`, `test_ingredients.py`, `test_enrich.py`, `test_restaurants.py`, `test_pricing.py`; fixture `tests/seed/fixtures/dishes.json` (about 30 hand-labeled dishes)

**Interfaces:**
- `rows.py`: `RawDish` dataclass (fields = MenuVision columns); `load_raw(path: Path) -> list[RawDish]`; `sample(rows: list[RawDish], per_cuisine: int = 50, seed: int = 42) -> list[RawDish]` (stratified, deterministic, sorted by `dish_id`).
- `mapping.py`: `map_diet(raw: str) -> set[Diet]` (`"none"` and `""` → empty set; `gluten-free`→`gluten_free` etc.); `map_spice(raw: str) -> Spice` (`very hot`→`very_hot`); `map_flavor(raw: str) -> Flavor` (`tangy`→`sour`, `spicy`→`savory`; unknown value raises `ValueError`); `map_price(raw: str) -> Price`; `map_cuisine(raw: str) -> Cuisine`.
- `ingredients.py`: `build_vocabulary(rows: list[RawDish], min_dishes: int = 15) -> list[str]` (normalized names appearing in at least `min_dishes` dishes, sorted); `dish_ingredients(raw: str) -> set[Ingredient]` using `normalize_ingredient`; a CLI `python -m app.seed.ingredients --write` regenerates `libs/common/src/dish_common/data/ingredients.json` from the full dataset.
- `enrich.py`: `class Enricher(Protocol)`: `enrich(dish: RawDish) -> Enrichment` with `Enrichment(temperature: Temperature, weight: Weight | None, dish_type: DishType)`; `RuleEnricher` implements it with keyword rules over name + description + ingredients (salad/ceviche/gazpacho/chilled/ice cream → `cold_dish`, else `hot_dish`; soup/salad/ceviche/sashimi → `light`; stew/fried/cream/cheese/lamb → `heavy`; otherwise `None`; dish_type by keyword table, else `other`).
- `restaurants.py`: `build_restaurants(cuisines: list[Cuisine]) -> list[RestaurantSpec]` (`RestaurantSpec(id, name, cuisine)`; 50 total, 3 for the ten largest cuisines and 2 for the rest; unique names ≤ 40 characters; deterministic); `assign(dishes, restaurants) -> dict[int, int]` (dish id → restaurant id, balanced within a cuisine).
- `pricing.py`: `price_ils(price: Price, dish_id: int) -> Decimal` (deterministic from `dish_id` within the Global Constraints ranges).

- [ ] **Step 1: Write failing tests** against the fixture: `test_sample_is_deterministic_and_stratified` (50 per cuisine, same output twice), `test_map_spice_very_hot`, `test_map_flavor_tangy_and_spicy`, `test_map_flavor_unknown_raises`, `test_map_diet_none_is_empty`, `test_ingredients_collapse_duplicates_and_drop_unknown` (Review Focus 1, 5), `test_build_vocabulary_applies_min_dishes_threshold`, `test_rule_enricher_matches_labeled_fixture` (at least 90% agreement on `dish_type`, 100% on obvious cases such as "Caesar Salad" → `salad`, `cold_dish`), `test_rule_enricher_unmatched_dish_is_other_with_no_weight`, `test_restaurants_count_unique_and_deterministic`, `test_every_dish_is_assigned_inside_its_cuisine`, `test_price_stays_inside_range_and_is_deterministic`, `test_loader_handles_blank_ingredients_and_padding` (Review Focus 5).
- [ ] **Step 2: Run to verify failure:** `cd services/catalog && uv sync --group seed && uv run pytest tests/seed -q` → FAIL.
- [ ] **Step 3: Implement** the modules. The keyword tables are yours to design against the fixture; keep them in one place (`enrich.py`).
- [ ] **Step 4: Verify:** tests PASS; ruff clean. Regenerate the ingredient vocabulary from the real dataset (downloads the 0.8 MB file into the git-ignored `data/raw/`; confirm with the user first), then re-run `libs/common` tests.
- [ ] **Step 5: Commit:** `feat(catalog): seed transforms, rule enrichment and ingredient vocabulary`.

## Task 7: Seed pipeline, CLI and load

**Files:**
- Create: `services/catalog/app/seed/pipeline.py`, `__main__.py`, `services/catalog/tests/seed/test_pipeline.py`

**Interfaces:**
- Consumes: Tasks 2, 3 and 6.
- Produces: `build_catalog(rows: list[RawDish], enricher: Enricher, embedder: EmbeddingProvider) -> CatalogData` (pure; `CatalogData` holds restaurants, dishes with tags and embeddings); `load_catalog(session: Session, data: CatalogData) -> LoadReport`, which in one transaction deletes existing Catalog rows and inserts the new ones (IDs preserved); `summarize(data: CatalogData) -> str` prints counts per tag group and the share of dishes with `dish_type = other`.
- Embedding text per dish: `f"{name}. {description}. Cuisine: {cuisine}. Ingredients: {ingredients}."`.
- CLI: `python -m app.seed [--source PATH] [--limit-per-cuisine 50]` downloads `data/train-00000-of-00001.parquet` from the MenuVision dataset into `data/raw/menuvision.parquet` if missing, uses `FastEmbedProvider` and `RuleEnricher`, loads the database, prints the summary. Every dish has `published = true`, `photo_url`/`photo_credit` NULL.

- [ ] **Step 1: Write failing tests** (fake embedder, fixture rows, temp-schema database): `test_build_catalog_tags_every_group_from_closed_vocabulary`, `test_load_is_idempotent_ids_and_counts_identical` (Review Focus 2: load twice, compare), `test_reload_keeps_dish_ids_stable`, `test_all_embeddings_share_model_id_and_dimensions`, `test_load_rolls_back_on_failure_leaving_previous_data` (inject an invalid row).
- [ ] **Step 2: Run to verify failure:** `cd services/catalog && uv run --env-file ../../.env pytest tests/seed/test_pipeline.py -q` → FAIL.
- [ ] **Step 3: Implement** the pipeline and CLI as specified.
- [ ] **Step 4: Verify tests:** PASS; ruff clean.
- [ ] **Step 5: Run the real seed locally** (needs the user's confirmation: downloads the dataset and the ~70 MB model on first run, writes to the local database): `cd services/catalog && uv run --env-file ../../.env python -m app.seed`. Expected: 1,000 dishes, 50 restaurants, summary printed. Run it a second time and confirm identical counts. Check with `psql`: `select count(*) from catalog.dish` = 1000.
- [ ] **Step 6: Commit:** `feat(catalog): seed pipeline and CLI`.

## Task 8: CI with PostgreSQL

**Files:**
- Modify: `.github/workflows/ci.yml`

**Interfaces:** Python matrix jobs for `services/catalog` and `services/profile` get a `postgres:16` service and `DATABASE_URL`; the role is created by the service container's env.

- [ ] **Step 1:** Add a `services.postgres` block (image `postgres:16`, `POSTGRES_USER/PASSWORD/DB` set to non-secret CI values, health check `pg_isready`) and `env: DATABASE_URL` to the `python` job. Run `uv sync --frozen --python 3.12 --group seed` where the project has the group.
- [ ] **Step 2: Verify:** YAML parses (`python3 -c "import yaml; yaml.safe_load(open('.github/workflows/ci.yml'))"`); the real run happens on GitHub after pushing (not here).
- [ ] **Step 3: Commit:** `ci: run Catalog and Profile tests against PostgreSQL`.

## Task 9: Docs

**Files:**
- Modify: `docs/spec.md` §5 (vocabulary tables and seed paragraph), `docs/decisions.md` (D40–D43), `docs/plan.md` (M1 items), `README.md` (layout and commands)

- [ ] **Step 1: `docs/spec.md` §5:** update the vocabulary table to the values in Task 1; state that the ingredient list is the normalized ingredients present in at least 15 dishes; note keyword-rule enrichment and empty photos for the keyless local seed.
- [ ] **Step 2: `docs/decisions.md`:** add D40 (vocabulary extensions and cuisine list), D41 (keyword-rule enrichment default; LLM and Unsplash are optional later providers), D42 (fastembed replaces sentence-transformers for the same model; amends D39), D43 (seed lives in the Catalog service; tests use temporary schemas).
- [ ] **Step 3: `docs/plan.md`:** tick M1 items as they land; change "with photos" to "photos deferred until an Unsplash key exists".
- [ ] **Step 4: `README.md`:** replace `scripts/seed/` in the layout with `services/catalog/app/seed/`; add commands for `alembic upgrade head`, `uv run --env-file ../../.env pytest`, and `python -m app.seed`.
- [ ] **Step 5: Verify:** `grep -rn "scripts/seed" README.md docs/spec.md docs/plan.md` shows no stale mention.
- [ ] **Step 6: Commit:** `docs: M1 vocabulary, decisions and commands`.

## Task 10 (optional, can wait for keys): Anthropic enricher and Unsplash photos

**Files:**
- Create: `services/catalog/app/seed/llm_enrich.py`, `photos.py`, tests `tests/seed/test_llm_enrich.py`, `test_photos.py`

**Interfaces:**
- `AnthropicEnricher(client, model: str)` implements `Enricher`; output validated against `Temperature`, `Weight`, `DishType`; any invalid output falls back to `RuleEnricher` for that dish.
- `PhotoProvider(Protocol)`: `photo_for(dish_type: DishType, cuisine: Cuisine) -> Photo | None`; `NullPhotoProvider` (default) and `UnsplashProvider(access_key: str, http: httpx.Client)` returning hotlink URL + photographer credit.
- The CLI picks these only when `ANTHROPIC_API_KEY` / `UNSPLASH_ACCESS_KEY` are set.

- [ ] Tests with mocked clients only: `test_invalid_llm_output_falls_back_to_rules`, `test_llm_output_outside_vocabulary_is_rejected`, `test_unsplash_result_carries_photographer_credit`, `test_missing_key_selects_null_provider`. Implement, verify, commit: `feat(seed): optional LLM enrichment and Unsplash photos`. Not verifiable against the real services until keys exist.

## Self-review notes

- **Spec coverage:** M1 items map to Tasks 3–7 (Catalog schema, Catalog API, Profile, seed, tests); vocabulary → Task 1; embeddings → Task 2; CI → Task 8; docs → Task 9. The "with photos" part of M1's done-when is deliberately deferred (call 7).
- **Names:** `Enricher`/`RuleEnricher`, `EmbeddingProvider`/`FakeEmbeddingProvider`/`FastEmbedProvider`, `temp_schema_engine`, `build_catalog`/`load_catalog` are used identically across tasks.
- **Risk:** keyword-rule quality is unproven until Task 6 runs against the fixture; the 90% target and the `other` share printed by `summarize` are the signals. If rules are poor, the fix is better rules or the optional LLM step (Task 10), not a vocabulary change.
