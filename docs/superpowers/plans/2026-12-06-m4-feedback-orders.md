# M4 Feedback, Never show and Orders Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Thumbs, Never show, mock orders and "relax" work end to end, so one integration test runs suggest → feedback → new suggestions → order → preferences changed.

**Architecture:** Pure feedback math lives in a new `services/recommender/app/feedback.py`. Four new Recommender routes lock the session row like the M3 routes. They call Profile through new write methods on `ProfileClient`, and Catalog through a new `CatalogClient.dish`. Profile gets `POST /profile/orders`, which saves the order and bumps tag and restaurant weights in one transaction.

**Tech Stack:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (sync, psycopg3), NumPy, httpx, pytest, hypothesis, ruff (line 100).

**Spec:** `docs/superpowers/specs/2026-12-06-m4-feedback-orders-design.md` (authority: `docs/spec.md` §3–§5, FR4, FR8–FR11, NFR1, NFR3).

## Global Constraints

- Run tests per service from its directory: `cd services/<svc> && uv run --env-file ../../.env pytest`. Never read or print `.env`. The suite needs the real local PostgreSQL (tests use temp schemas) and must leave the real schemas untouched. Do not start servers, run migrations on the real DB, call Bedrock, or install packages; ask the controller if something seems to need it.
- `filter_mask` in `services/recommender/app/search.py` is the ONLY place exclusion logic lives. Never reimplement exclusions.
- A plain 👎 never creates a ban. Relax never touches Profile bans or hated ingredients.
- Profile, Catalog failure → `UnavailableError` (HTTP 503 `UNAVAILABLE`); nothing is committed to the session and no event is written.
- No schema migration is needed (no new columns). `W_NOVELTY` stays 0.0. Agent prompt unchanged.
- Constants live in one place each: `services/recommender/app/feedback.py` (`ALPHA = 0.4`, `BETA = 0.4`, `TAG_STEP = 0.5`, tag weights clamped to [-1.0, 1.0]) and `services/profile/app/orders.py` (`ORDER_STEP = 0.25`, `ORDER_CAP = 2.0`).
- After feedback and never-show, the response is `SuggestionsOut` from the existing agent run (`NEXT_SET_COUNT = 3` applies because dishes were already shown).
- Commit trailer on every commit: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Lint: `uv run ruff check . && uv run ruff format --check .` in each touched service.

## Review Focus

1. Never show applies to the very next suggestions of the same session, and a ban that appears after a dish was shown blocks ordering it. Tests: Task 4 (ban applies next) and Task 5 (order of a newly banned dish rejected).
2. Eligibility check at order time must ignore `shown` (the dish is in it by definition) and session tags. Test: Task 5 (shown, unbanned dish is accepted).
3. Ingredient scope with an ingredient the dish does not have must be rejected, with nothing sent to Profile. Test: Task 4.
4. Double-tapped Never show (Profile 409) is success; repeated orders stay bounded by `ORDER_CAP`. Tests: Task 3 and Task 1.
5. 👎 or 👍 with no want vector, a zero result vector, an unshown dish, or an unknown session must not crash or change state. Tests: Task 2 and Task 4.

---

### Task 1: Profile `POST /profile/orders`

**Files:**
- Create: `services/profile/app/orders.py`
- Modify: `services/profile/app/schemas.py`, `services/profile/app/routes.py`
- Test: `services/profile/tests/test_orders_api.py`

**Interfaces:**
- Produces: `POST /profile/orders` body `{dish_id: int (>=1), restaurant_id: int (>=1), tags: list[str]}` → 201 `{id: int, dish_id: int, created_at: datetime}`.
- Produces in `app/orders.py`: `ORDER_STEP = 0.25`, `ORDER_CAP = 2.0`, `record_order(session: Session, dish_id: int, restaurant_id: int, tags: list[str]) -> Order` (adds the order and upserts weights; does NOT commit).
- Schema `OrderIn` validates every tag with the same rule as `PreferableIn` for type tag. Extract that rule into a shared function `validate_tag(value: str) -> str` in `schemas.py` and use it from both. Duplicate tags are collapsed.

- [ ] **Step 1: Write failing tests** in `test_orders_api.py` (use the `client`/`engine` fixtures from `test_profile_api.py`; copy them into this file or move to `conftest.py` if that is cleaner).
  - `test_order_creates_order_and_weights`: POST `{dish_id: 7, restaurant_id: 3, tags: ["cuisine:thai", "weight:light"]}` → 201. GET `/profile` shows preferables `tag cuisine:thai` weight 0.25, `tag weight:light` 0.25, `restaurant 3` weight 0.25. One `Order` row with `dish_id=7`, `mock=True`.
  - `test_repeat_orders_increase_and_cap`: nine orders of the same body → weights are exactly `2.0` (cap), nine Order rows.
  - `test_invalid_tag_rejected_and_nothing_saved`: tags `["cuisine:nope"]` → 422, zero orders, zero preferables.
  - `test_failure_rolls_back_everything`: monkeypatch `app.orders.record_order`'s weight upsert (or a function it calls) to raise after the order is added; the endpoint returns 500 and neither the order nor any preferable exists.
  - `test_order_leaves_favorites_alone`: favorites `[5]` set via PUT; after an order, `favorites == [5]`.
  - `test_reset_removes_orders`: after an order, `POST /profile/reset` → zero orders (already true; pins it).
- [ ] **Step 2: Run** `cd services/profile && uv run --env-file ../../.env pytest tests/test_orders_api.py -v`. Expected: FAIL (404 / import errors).
- [ ] **Step 3: Implement** `record_order`. Ensure the demo user (`_ensure_user` pattern from `routes.py`), add the `Order`, then for each distinct tag plus the restaurant do a PostgreSQL upsert (`pg_insert(Preferable)...on_conflict_do_update` on `(user_id, type, value)`) with insert weight `min(ORDER_STEP, ORDER_CAP)` and update weight `least(Preferable.weight + ORDER_STEP, ORDER_CAP)`. Restaurant preferable value is `str(restaurant_id)`, type `restaurant`; tag type `tag`. Route commits once; on any exception roll back (do not catch broadly).
- [ ] **Step 4: Run** the new tests plus `uv run --env-file ../../.env pytest` and ruff. Expected: all pass.
- [ ] **Step 5: Commit** `feat(profile): POST /profile/orders saves an order and raises weights`.

---

### Task 2: Pure feedback math in the Recommender

**Files:**
- Create: `services/recommender/app/feedback.py`
- Test: `services/recommender/tests/test_feedback.py`

**Interfaces:**
- Produces (all pure, no I/O):
  - `ALPHA`, `BETA`, `TAG_STEP`, `TAG_WEIGHT_LIMIT = 1.0` as in Global Constraints.
  - `rocchio(want: np.ndarray | None, dish_vec: np.ndarray, rating: Literal["up", "down"]) -> np.ndarray | None`: up with `want=None` returns the L2-normalized `dish_vec`; down with `want=None` returns None; otherwise `want ± α/β·dish_vec`, L2-normalized; if the result is zero or non-finite, or shapes differ, return `want` unchanged.
  - `adjust_tag_weights(weights: Mapping[str, float], dish_tags: Iterable[str], rating) -> dict[str, float]`: each tag moves by `±TAG_STEP`, clamped to [-1.0, 1.0]; returns a new dict.
  - `dish_tag_list(tags: Mapping[str, list[str]]) -> list[str]`: `"group:value"` strings, sorted.
  - `relax(required: Iterable[str], excluded: Iterable[str], tag_weights: Mapping[str, float]) -> tuple[frozenset[str], frozenset[str], dict[str, float]]`: returns empty required, empty excluded, and only the weights `>= 0`.
  - `is_eligible(index: CatalogIndex, profile: ProfileData, dish_id: int) -> bool`: builds the context with `build_context(index, profile, SessionTags(frozenset(), frozenset(), frozenset()), None, ())` (empty `shown`, no session tags) and returns `filter_mask(index, ctx)[row]`; False when the dish is not in the index.

- [ ] **Step 1: Write failing tests**
  - `test_rocchio_up_moves_toward_dish`, `test_rocchio_down_moves_away` (cosine with the dish increases/decreases; result has unit norm).
  - `test_rocchio_up_from_none_is_dish_vector`, `test_rocchio_down_from_none_is_none`.
  - `test_rocchio_zero_result_keeps_old_vector` (down with `want` equal to `dish_vec * 0.4`... choose values so the result is exactly zero) and `test_rocchio_shape_mismatch_keeps_old_vector`.
  - `test_adjust_tag_weights_steps_and_clamps`: from `{}`: up gives `0.5`; up twice gives `1.0`; three times still `1.0`; down from 1.0 gives `0.5`; input mapping not mutated.
  - `test_relax_clears_required_excluded_and_negative_weights`: weights `{"a:b": -1.0, "c:d": 0.0, "e:f": 0.5}` → `{"c:d": 0.0, "e:f": 0.5}`.
  - `test_is_eligible_*`: using `make_snapshot` and `CatalogIndex.from_snapshot`: eligible when no bans; False for banned dish, banned restaurant, hated ingredient present on the dish; True for a dish that is in `shown` of some session (the function has no shown input); False for an id not in the index.
  - Hypothesis property: for any finite want/dish vectors, `rocchio` returns None or a finite vector of norm ≈ 1 with unchanged shape.
- [ ] **Step 2: Run** `cd services/recommender && uv run --env-file ../../.env pytest tests/test_feedback.py -v`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** the functions above in `app/feedback.py`.
- [ ] **Step 4: Run** the new tests and ruff. Expected: pass.
- [ ] **Step 5: Commit** `feat(recommender): feedback math (Rocchio, tag weights, relax, eligibility)`.

---

### Task 3: Client write methods, Catalog dish lookup and test fakes

**Files:**
- Modify: `services/recommender/app/clients.py`, `services/recommender/app/deps.py`, `services/recommender/tests/conftest.py`
- Test: `services/recommender/tests/test_clients.py` (extend)

**Interfaces:**
- Produces in `clients.py`:
  - `class CanonicalDish(BaseModel)`: `id: int`, `restaurant_id: int`, `tags: dict[str, list[str]]`.
  - `CatalogClient.dish(dish_id: int) -> CanonicalDish` (GET `/dishes/{id}`; HTTP 404 → `dish_common.NotFoundError("dish not found")`; every other failure or malformed body → `UnavailableError`).
  - `ProfileClient.add_hard_pref(type: str, value: str, source: str = "feedback") -> None` (POST `/profile/hard-prefs`; HTTP 409 returns normally; other failures → `UnavailableError`).
  - `ProfileClient.create_order(dish_id: int, restaurant_id: int, tags: list[str]) -> int` (POST `/profile/orders`; returns the order id; failures or a malformed body → `UnavailableError`).
- Produces in `deps.py`: `get_catalog_client() -> CatalogClient` (lru_cached, `Settings.catalog_url`, `Settings.http_timeout`).
- Produces in `tests/conftest.py`: `Fakes` gains `hard_pref_calls: list[tuple[str, str, str]]`, `orders: list[dict]` and `profile_write_down: bool`; the fake catalog derives `dish()` from `fakes.snapshot`. `_FakeProfileClient.add_hard_pref` appends to `hard_pref_calls` AND appends a `HardPref` to `fakes.profile.hard_prefs` (so the next request sees the ban; skip the append if the same type/value exists). `_FakeProfileClient.create_order` appends to `fakes.orders`, bumps `fakes.profile.preferables` (tag and restaurant) by the same +0.25 capped at 2.0 rule, and returns an incrementing id. Both raise `UnavailableError` when `profile_write_down`. `_FakeCatalogClient.dish(id)` returns a `CanonicalDish` from the snapshot or raises `NotFoundError`; it raises `UnavailableError` when `catalog_down`. The `api` fixture overrides `get_catalog_client`.

- [ ] **Step 1: Write failing tests** in `test_clients.py` with `httpx.MockTransport`: `dish` parses a body and sends `GET /dishes/7`; 404 raises `NotFoundError`; 500 and malformed body raise `UnavailableError`. `add_hard_pref` posts JSON `{"type", "value", "source": "feedback"}`; 409 returns None; 500 raises `UnavailableError`. `create_order` posts `{"dish_id", "restaurant_id", "tags"}` and returns the `id` from a 201 body; 500 and a body without `id` raise `UnavailableError`. Existing tests must keep passing (the exception messages stay free of URLs and bodies, as in `_get_json`).
- [ ] **Step 2: Run** `uv run --env-file ../../.env pytest tests/test_clients.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Generalize `_get_json` into a `_request_json(method, base_url, path, timeout, transport, what, json=None, ok_statuses=())` helper (keep `_get_json` callers working), reusing the same fixed-message error mapping. Add the fakes described above to `conftest.py`.
- [ ] **Step 4: Run** the whole recommender suite and ruff. Expected: pass.
- [ ] **Step 5: Commit** `feat(recommender): profile write client, catalog dish lookup, test fakes`.

---

### Task 4: `/feedback` and `/never-show` routes

**Files:**
- Modify: `services/recommender/app/schemas.py`, `services/recommender/app/routes.py`, `services/recommender/app/agent/graph.py` (only the `EXHAUSTED_MESSAGE` text)
- Test: `services/recommender/tests/test_api_feedback.py`

**Interfaces:**
- Consumes: Task 2 functions, Task 3 clients (`ProfileDep`, and a new `CatalogDep` is not needed here).
- Produces schemas: `FeedbackRequest(dish_id: int, rating: Literal["up","down"])`; `NeverShowRequest(dish_id: int, scope: Literal["restaurant","dish","ingredient"], ingredient: str | None = None)` with a validator: `ingredient` is required for scope `ingredient`, must be a value of `dish_common.vocabulary.Ingredient`, and must be None for the other scopes.
- Produces routes: `POST /sessions/{session_id}/feedback` and `POST /sessions/{session_id}/never-show`, both returning `SuggestionsOut` (200).
- `EXHAUSTED_MESSAGE` becomes `"No more dishes match right now. You can relax this session's preferences to see more."`; update any existing test that pins the old text.

Route behavior (both): `_lock_session`; the dish must be in `row.shown_dish_ids` else `DomainError("dish was not shown in this session")`; get the index from `provider.get()`.
- `/feedback`: set `row.want_vec` from `rocchio(...)` using the dish's embedding row (`index.embeddings[index.row_of(dish_id)]`; a dish missing from the index is a `DomainError`), set `row.tag_weights` from `adjust_tag_weights(row.tag_weights, dish_tag_list(index.meta[dish_id].tags), rating)`, add event `feedback` `{dish_id, rating}`, run `runner.run(_state_from_row(row), AgentRequest())`, return `_finish(db, row, result, None, answered=True)` (answered=True so the feedback survives an exhausted result).
- `/never-show`: compute the value: restaurant → `str(index.restaurant_ids[row])`; dish → `str(dish_id)`; ingredient → the given ingredient, which must be in `index.meta[dish_id].tags.get("ingredient", [])` else `DomainError`. Type names: `banned_restaurant`, `banned_dish`, `hated_ingredient`. Call `profile_client.add_hard_pref(type, value)` BEFORE touching the row; a failure raises 503 and writes nothing. Add event `never_show` `{dish_id, scope}`, run the agent as above, return `_finish(..., answered=True)`.

- [ ] **Step 1: Write failing tests** (use the `gapi`-style fixture with `GRAPH_DISHES` and a scripted `FakeLlm` or `fakes.llm = None` for score order; see `test_api_agent.py`). Show a first set with `/suggestions` first.
  - `test_thumb_up_moves_want_vec_and_tag_weights`: after 👍 on a shown dish the row's `want_vec` is not None and `tag_weights` has `cuisine:...: 0.5`; response has 3 suggestions, none already shown; one `feedback` event.
  - `test_thumb_down_changes_weights_and_never_bans`: after 👎 `fakes.hard_pref_calls == []`, profile hard_prefs unchanged, the disliked dish is not suggested again, weights are `-0.5`.
  - `test_thumb_down_without_want_vec_keeps_it_none`.
  - `test_feedback_unshown_dish_is_rejected`: 4xx, row and events unchanged. `test_feedback_unknown_session_404`.
  - `test_feedback_exhausted_still_saves_feedback`: a session with only the shown dishes eligible → `exhausted: true` and the new `tag_weights` are persisted.
  - `test_never_show_restaurant_bans_and_applies_next`: after never-show scope restaurant, `fakes.hard_pref_calls == [("banned_restaurant", "<id>", "feedback")]`; the returned suggestions contain no dish of that restaurant; a follow-up `/suggestions` also contains none.
  - `test_never_show_dish_and_ingredient` (value formats `"<dish_id>"` and e.g. `"garlic"`).
  - `test_never_show_ingredient_not_on_dish_rejected`: 4xx and `hard_pref_calls == []`.
  - `test_never_show_profile_down_is_503_and_writes_nothing`: `profile_write_down=True` → 503 `UNAVAILABLE`, no event, row unchanged.
  - `test_never_show_conflict_counts_as_success`: pre-load the ban in `fakes.profile.hard_prefs` and have the fake raise nothing (the fake skips duplicates) → 200.
  - schema tests: ingredient missing for scope `ingredient` → 422; ingredient given with scope `dish` → 422; unknown ingredient → 422.
- [ ] **Step 2: Run** `uv run --env-file ../../.env pytest tests/test_api_feedback.py -v`. Expected: FAIL (404 on routes).
- [ ] **Step 3: Implement** the schemas and the two routes in `routes.py`, reusing `_lock_session`, `_state_from_row`, `_finish`.
- [ ] **Step 4: Run** the whole suite and ruff. Expected: pass.
- [ ] **Step 5: Commit** `feat(recommender): thumbs feedback and Never show routes`.

---

### Task 5: `/orders` and `/relax` routes

**Files:**
- Modify: `services/recommender/app/schemas.py`, `services/recommender/app/routes.py`
- Test: `services/recommender/tests/test_api_orders.py`

**Interfaces:**
- Produces schemas: `OrderRequest(dish_id: int)`, `OrderOut(order_id: int, dish_id: int)`.
- Produces routes: `POST /sessions/{session_id}/orders` → 201 `OrderOut`; `POST /sessions/{session_id}/relax` → 200 `SessionOut`.
- Consumes: `get_catalog_client` (add `CatalogDep` in `routes.py`), `is_eligible`, `relax`.

Order flow, in this order: `_lock_session`; dish must be in `row.shown_dish_ids` else `DomainError`; `profile = profile_client.profile()`; `is_eligible(index, profile, dish_id)` else `DomainError("dish is no longer available")`; `dish = catalog_client.dish(dish_id)`; `order_id = profile_client.create_order(dish.id, dish.restaurant_id, dish_tag_list(dish.tags))`; then add event `order` `{dish_id, order_id}` and commit. Any exception earlier writes nothing. The request body is never used for restaurant or tags.

Relax: `_lock_session`; set `row.required_tags`, `row.excluded_tags` (empty lists) and `row.tag_weights` via `relax(...)`; add event `relax`; commit; return `_session_out(row)`.

- [ ] **Step 1: Write failing tests**
  - `test_order_happy_path`: show a set, order a shown dish → 201; `fakes.orders` has one entry with the Catalog's restaurant id and tags (not anything the client sent); one `order` event with the order id.
  - `test_order_unshown_dish_rejected` (4xx, no order). `test_order_unknown_session_404`.
  - `test_order_dish_banned_after_shown_is_rejected`: add a `banned_dish` to `fakes.profile.hard_prefs` after showing → 4xx, no order, no event. Same for a banned restaurant and a hated ingredient.
  - `test_order_of_shown_unbanned_dish_is_accepted_even_if_session_excludes_its_tags`: session created with `excluded_tags` that match the dish after it was shown (set directly on the row) → still 201 (session tags are not re-checked, and `shown` is ignored).
  - `test_order_profile_down_is_503_and_writes_nothing`; `test_order_catalog_down_is_503`.
  - `test_relax_clears_session_constraints_but_not_bans`: session with required, excluded, preferred tags and weights `{a: -1.0, b: 0.5}`, plus a Profile ban; after relax: required and excluded empty, preferred unchanged, weights `{b: 0.5}`, `want_vec` and `shown_dish_ids` unchanged, `fakes.hard_pref_calls` unchanged, the ban still in `fakes.profile.hard_prefs`; one `relax` event.
  - `test_relax_then_suggestions_returns_dishes_again`: a session whose `required_tags` match nothing is exhausted; after relax `/suggestions` returns dishes.
- [ ] **Step 2: Run** `uv run --env-file ../../.env pytest tests/test_api_orders.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the schemas, `CatalogDep`, and the two routes.
- [ ] **Step 4: Run** the whole suite and ruff. Expected: pass.
- [ ] **Step 5: Commit** `feat(recommender): mock orders and relax routes`.

---

### Task 6: Full-loop integration test, NFR1 property and docs

**Files:**
- Test: `services/recommender/tests/test_loop.py`; modify `services/recommender/tests/test_agent_property.py` (or `test_property.py`, wherever the NFR1 property lives)
- Modify: `docs/decisions.md` (add D52 after D51), `docs/plan.md` (tick the M4 items), `README.md` (list the new endpoints, if it lists the existing ones)

**Interfaces:**
- Consumes: everything above, through the HTTP API with the `api` fixture and its fakes.

- [ ] **Step 1: Write the loop test** `test_full_loop_suggest_feedback_order_preferences`: create a session; `/suggestions` (first set, 2 dishes); 👎 the first dish → 3 new dishes, none repeated, disliked dish absent; Never show scope restaurant on one of the shown dishes → 3 new dishes, none from that restaurant; order a shown dish → 201; assert `fakes.orders` has the order, `fakes.profile.preferables` now holds the dish's tags and restaurant with weight 0.25 each; then create a NEW session and assert the ordered dish's restaurant now scores higher than before (compare the `score` of that restaurant's dish in the first suggestions of a fresh session before and after the order, using the same snapshot and no LLM). Assert event types for the first session in order: `suggestions, feedback, never_show, order`.
- [ ] **Step 2: Extend the NFR1 property test** with a never-show step: for random sessions, after `never-show` on a shown dish for each scope, no suggestion returned afterwards (any number of further `/suggestions` and `/feedback` calls) violates the new ban. Reuse the property's existing generators and the "violation" check it already has.
- [ ] **Step 3: Run** the new tests, then the whole recommender and profile suites and ruff in both services. Expected: pass.
- [ ] **Step 4: Docs.** Add D52 (M4 decisions: deterministic feedback, constants and their locations, relax scope, order eligibility rule, never-show 409 = success, orders update weights with cap) next to D51. Tick the M4 items in `docs/plan.md`. Do not claim a real-DB hand test was done.
- [ ] **Step 5: Commit** `test(recommender): full feedback/order loop; docs: D52`.

---

## Self-review notes

- Spec coverage: thumbs (Task 2, 4), Never show with Profile persistence and next-request effect (Task 3, 4), orders with shown/eligible check, Catalog canonical data and one Profile transaction (Task 1, 3, 5), relax (Task 5), no repeats (existing; loop test), "no candidates left" message (Task 4), NFR1 (Task 6), done-when loop test (Task 6).
- The loop test uses a stateful fake Profile that mirrors the order rule, so the real Profile weight logic is covered by Task 1's tests and the Recommender's consumption of the result by Task 6. A true cross-service run belongs to the M6 E2E smoke.
- `_lock_session`, `_state_from_row` and `_finish` stay in `routes.py`; the new routes live there too (file stays under about 400 lines).
