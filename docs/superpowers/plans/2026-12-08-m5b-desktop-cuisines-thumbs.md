# M5b Implementation Plan: desktop layout, cuisine onboarding, thumb learning

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a desktop layout (phone layout kept behind a toggle), onboarding by cuisine with an Unsplash photo per cuisine, and 👍/👎 that slightly nudge long-term weights.

**Architecture:** Thumbs call a new Profile `POST /profile/nudges` (same `preferable` rows as orders, clamp [−2, 2]); scoring uses a symmetric squash so learned dislikes lower rank but never exclude. Cuisine picks are Profile rows of type `favorite_cuisine`; the session want vector averages one centroid per picked cuisine with the favorite dishes. Catalog gets a `cuisine_photo` table, `GET /cuisines` and a seed step. The web gets a layout flag and two layout modes of one component tree.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, NumPy, pytest, ruff (line 100); Next.js 15, React 19, TypeScript strict, Tailwind v4, Vitest 3.

**Spec:** `docs/superpowers/specs/2026-12-08-m5b-desktop-cuisines-thumbs-design.md` (approved). Same branch `feat/m5-ui`.

## Global Constraints

- NFR1: exclusions stay only in `filter_mask`; add none, remove none. A thumb never bans anything.
- Thumb steps per 👍 (positive) / 👎 (negative): cuisine `0.06`, dish_type `0.04`, ingredient `0.02` (each ingredient). Other tag groups are not touched.
- Weight clamp for nudges: `[-2, 2]`. Nudge endpoint validates `|delta| <= 0.1` and at most 40 tags per call.
- `W_LONG_TERM` stays `0.3`; long-term squash is `x / (1 + |x|)` (no negative clamp).
- Prompt version stays `m3-v2`; no change to the agent, Rocchio or session tag weights.
- Cuisine picks: `preferable` type `favorite_cuisine`, value a `Cuisine` member, weight `1.0`, source onboarding. At least 1 pick in the UI.
- Photos: NFR8/D47 (https only, utm params, credit linked to photographer, "Illustrative photo", placeholder when missing). Reuse the validation in `services/catalog/app/seed/photos.py`; never read or print `.env`; `UNSPLASH_ACCESS_KEY` only from the environment.
- Layout flag: localStorage key `df.layout`, values `desktop` (default) | `phone`; any other stored value means `desktop`. Phone styles stay in the code.
- Python: `uv run pytest`, `uv run ruff check`, `uv run ruff format --check` per service; web: `npx vitest run`, `npm run typecheck`. Do not start servers, builds or installs without the user's confirmation (builds for `npm run build` were approved earlier for subagents; nothing else).
- Commits end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- `docs/presentations/` is never touched or linked.

## Review Focus

1. A heavily disliked cuisine must still be returned when nothing else is eligible (Task 3).
2. A failed Profile nudge must not break the thumb: session feedback still succeeds and the response says `learning: "failed"` (Task 4).
3. A picked cuisine with no dishes in the index, or an unknown cuisine value, must not crash session creation (Tasks 2, 5).
4. A cuisine without a photo, and Unsplash rate-limiting part-way through the seed, must give a placeholder tile and a rerunnable seed, never a half-applied crash (Tasks 6, 7, 9).
5. A corrupt or missing `df.layout` value falls back to desktop (Task 11); a NaN or oversized delta is rejected by the nudge endpoint (Task 1).

---

## File Structure

- Profile: `services/profile/app/nudges.py` (new), `app/routes.py`, `app/schemas.py`, `app/models.py` unchanged; tests `tests/test_nudges_api.py`, `tests/test_favorite_cuisines_api.py`.
- Recommender: `app/search.py` (squash), `app/clients.py` (`nudge`, `ProfileData.favorite_cuisines`), `app/feedback.py` (steps, `thumb_nudges`), `app/routes.py` (feedback route, session creation), `app/schemas.py` (`learning`), `app/context.py` (`want_vector`).
- Catalog: `app/models.py` (`CuisinePhoto`), `migrations/versions/0003_cuisine_photo.py`, `app/routes.py` + `app/schemas.py` (`/cuisines`), `app/seed/photos.py` (generic fetch), `app/seed/apply_cuisine_photos.py` (new).
- Web: `lib/types.ts`, `lib/api.ts`, `lib/cuisines.ts` (new, replaces `lib/tiles.ts`), `lib/layout-flag.ts` + `lib/layout-view.tsx` + `components/LayoutToggle.tsx` (new), `components/AppShell.tsx`, `app/page.tsx`, `app/onboarding/page.tsx`, `app/settings/page.tsx`, `lib/settings.ts`, `lib/helper-state.ts`.
- Docs: `docs/spec.md`, `docs/decisions.md` (D54), `docs/plan.md` (M5b), `README.md`.

---

### Task 1: Profile `POST /profile/nudges`

**Files:**
- Create: `services/profile/app/nudges.py`, `services/profile/tests/test_nudges_api.py`
- Modify: `services/profile/app/schemas.py`, `services/profile/app/routes.py`

**Interfaces:**
- Produces: `POST /profile/nudges`, body `{"tags": [{"tag": "cuisine:italian", "delta": -0.06}, ...]}`, response 204. Python: `NUDGE_FLOOR = -2.0`, `NUDGE_CAP = 2.0`, `apply_nudges(session: Session, nudges: Sequence[tuple[str, float]]) -> None` (flushes only; the route commits).
- Schemas: `NudgeIn(tag: str, delta: float)`, `NudgesIn(tags: list[NudgeIn])`. `tag` is checked with the existing `validate_tag`; `delta` is finite and `abs(delta) <= 0.1` and non-zero; `tags` has 1 to 40 items. Duplicate tags in one call are summed before applying.

- [ ] **Step 1: Write failing tests** in `test_nudges_api.py`, following the style of `test_orders_api.py`: `test_nudge_creates_row_with_delta` (new tag `cuisine:italian` delta −0.06 → weight −0.06); `test_nudge_adds_to_existing_order_weight` (after an order raised it to 0.25, a −0.06 nudge gives 0.19); `test_nudge_clamps_at_floor_and_cap` (start 1.99 plus 0.06 → 2.0; start −1.99 plus −0.06 → −2.0); `test_duplicate_tags_in_one_call_are_summed`; `test_rejects_bad_input` (delta 0.5, delta `NaN`/`Infinity` sent as JSON that the API rejects, empty list, 41 tags, tag `cuisine:atlantis`, delta 0 → all 422, nothing written).
- [ ] **Step 2: Run** `cd services/profile && uv run pytest tests/test_nudges_api.py -v`. Expected: FAIL (404 or import error).
- [ ] **Step 3: Implement** `apply_nudges` with one `pg_insert ... on_conflict_do_update` per distinct tag, `weight = greatest(NUDGE_FLOOR, least(NUDGE_CAP, preferable.weight + :delta))`, the insert value clamped the same way; reuse the `_ensure_user` pattern from `routes.py`. Add the route `@router.post("/profile/nudges", status_code=204)` that calls `_ensure_user`, `apply_nudges`, commits, and rolls back on any exception like `create_order`.
- [ ] **Step 4: Run** the same command plus `uv run pytest -q` and `uv run ruff check . && uv run ruff format --check .`. Expected: all pass.
- [ ] **Step 5: Commit** `feat(profile): nudges endpoint for thumb learning`.

---

### Task 2: Profile favorite cuisines

**Files:**
- Modify: `services/profile/app/schemas.py`, `services/profile/app/routes.py`
- Create: `services/profile/tests/test_favorite_cuisines_api.py`

**Interfaces:**
- Produces: `PUT /profile/favorite-cuisines`, body `{"cuisines": ["italian", ...]}` (1 to 20 distinct values, each a `dish_common.vocabulary.Cuisine` member; an empty list is allowed and clears), response `ProfileOut`. `ProfileOut` gains `favorite_cuisines: list[str]` (rows of type `favorite_cuisine`, in id order). `PreferableType` gains `favorite_cuisine`. `GET /profile`'s `preferables` list keeps including every row, as today.
- Rows: `type="favorite_cuisine"`, `value=<cuisine>`, `weight=1.0`; replace-all semantics like `PUT /profile/favorites` (delete old rows of that type, insert new, `ConflictError` on `IntegrityError`).

- [ ] **Step 1: Write failing tests**: `test_put_cuisines_saves_and_returns_profile` (response `favorite_cuisines == ["italian","thai"]`); `test_put_replaces_previous_picks`; `test_empty_list_clears`; `test_unknown_cuisine_is_422`; `test_duplicates_are_collapsed`; `test_reset_removes_cuisine_picks` (existing `/profile/reset` deletes all `Preferable` rows; assert it); `test_thumb_tag_rows_are_not_favorite_cuisines` (a `tag` row `cuisine:italian` does not appear in `favorite_cuisines`).
- [ ] **Step 2: Run** `uv run pytest tests/test_favorite_cuisines_api.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** schema `FavoriteCuisinesIn`, the route, and the `_profile()` field.
- [ ] **Step 4: Run** the full Profile suite and ruff. Expected: pass; existing profile tests that compare the whole `ProfileOut` JSON are updated for the new field.
- [ ] **Step 5: Commit** `feat(profile): favorite cuisines`.

---

### Task 3: Symmetric long-term squash in scoring

**Files:**
- Modify: `services/recommender/app/search.py` (`_long_term`), `services/recommender/tests/test_search.py` (and any test asserting the old clamp)

**Interfaces:**
- Consumes: `Context.long_term.tag_weights` / `restaurant_weights` (unchanged).
- Produces: `_long_term` returns values in (−1, 1): `x / (1 + abs(x))`, no `np.maximum`. `W_LONG_TERM` unchanged at `0.3`.

- [ ] **Step 1: Write failing tests**: `test_negative_long_term_weight_lowers_score` (two otherwise identical dishes; the one tagged `cuisine:thai` with weight −2.0 scores lower by `0.3 * 2/3` ± 1e-9 than the one without); `test_long_term_effect_is_bounded` (huge positive and negative weights change a score by at most 0.3); `test_disliked_cuisine_stays_eligible` (index where every dish is `cuisine:thai`, weight −2.0 for it: `search()` still returns candidates, and `filter_mask` is all True for them). Update the existing test(s) that expected negatives to be ignored.
- [ ] **Step 2: Run** `cd services/recommender && uv run pytest tests/test_search.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the change in `_long_term`.
- [ ] **Step 4: Run** the full Recommender suite (`uv run pytest -q`) and ruff. Expected: pass; the property tests for NFR1 still pass.
- [ ] **Step 5: Commit** `feat(recommender): symmetric long-term squash so learned dislikes lower rank`.

---

### Task 4: Thumbs write long-term nudges

**Files:**
- Modify: `services/recommender/app/clients.py`, `app/feedback.py`, `app/routes.py` (`feedback`), `app/schemas.py` (`SuggestionsOut`), `app/deps.py` only if the Profile client is injected there
- Test: `services/recommender/tests/test_feedback.py`, `test_clients.py`, `test_api_feedback.py`

**Interfaces:**
- Consumes: Task 1 endpoint. `dish_tag_list(tags) -> list[str]` (sorted `group:value` strings).
- Produces: `THUMB_STEP: dict[str, float] = {"cuisine": 0.06, "dish_type": 0.04, "ingredient": 0.02}` and `thumb_nudges(dish_tags: Iterable[str], rating: Rating) -> list[tuple[str, float]]` in `feedback.py` (only groups in `THUMB_STEP`; sign + for "up", − for "down"; output sorted by tag). `ProfileClient.nudge(self, nudges: list[tuple[str, float]]) -> None` posts `{"tags": [{"tag":..,"delta":..}]}` to `/profile/nudges` (204 expected, any failure raises `UnavailableError` like other client methods). `SuggestionsOut.learning: Literal["saved", "failed", "none"] = "none"`.
- Behavior: in the `feedback` route, after the session updates (Rocchio, tag weights, event row) and before the agent run, call `nudge`; on `UnavailableError` (or any `DomainError` from the client) set `learning = "failed"` and log a warning without payload details, otherwise `"saved"`. The route then returns the normal suggestions with `learning` set. Only `feedback` sets it; every other route returns `"none"`.

- [ ] **Step 1: Write failing tests**: `test_thumb_nudges_steps_and_signs` (dish tags with cuisine, dish_type, two ingredients, diet, price → exactly 4 nudges with the spec values, other groups absent; "down" negates); `test_client_nudge_posts_expected_body` (stub transport, as in `test_clients.py`); `test_client_nudge_failure_raises_unavailable`; in `test_api_feedback.py`: `test_feedback_nudges_profile_and_reports_saved` (fake profile client records the call), `test_nudge_failure_does_not_break_feedback` (fake raises → 200, suggestions returned, `learning == "failed"`, session weights still changed), `test_other_routes_report_learning_none`.
- [ ] **Step 2: Run** `uv run pytest tests/test_feedback.py tests/test_clients.py tests/test_api_feedback.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the constants, `thumb_nudges`, `ProfileClient.nudge`, the route change and the schema field. The nudge call happens once per request (not retried).
- [ ] **Step 4: Run** the full Recommender suite and ruff. Expected: pass.
- [ ] **Step 5: Commit** `feat(recommender): thumbs nudge long-term weights through Profile`.

---

### Task 5: Cuisine-based want vector

**Files:**
- Modify: `services/recommender/app/clients.py` (`ProfileData.favorite_cuisines: list[str] = []`), `app/context.py`, `app/routes.py:66` (session creation)
- Test: `services/recommender/tests/test_context.py`, `tests/test_api.py`

**Interfaces:**
- Consumes: Task 2 (`favorite_cuisines` in `GET /profile`), `CatalogIndex.tag_column("cuisine:<name>")`, `index.tags`, `index.embeddings`, `index.row_of`.
- Produces: `want_vector(index: CatalogIndex, favorite_ids: Iterable[int], favorite_cuisines: Iterable[str] = ()) -> np.ndarray | None`. Parts: the mean of favorite-dish embeddings (if any found) as one part, plus one centroid (mean of embeddings of dishes with that cuisine tag) per cuisine that has dishes; the result is the L2-normalized mean of all parts, equal weights; None when there are no parts or the norm is not finite or ≤ 1e-9. Unknown cuisine strings and cuisines with no dishes are skipped silently (no exception). The session-creation call passes `profile.favorite_cuisines`.

- [ ] **Step 1: Write failing tests**: `test_cuisines_only_gives_centroid_direction`; `test_favorites_and_cuisines_average_equally_by_part`; `test_cuisine_without_dishes_is_skipped` and `test_unknown_cuisine_is_skipped` (result equals the favorites-only vector, or None if nothing else); `test_no_inputs_returns_none`; existing favorites-only tests keep passing unchanged; one API test that a profile with only `favorite_cuisines` creates a session whose `want_vec` is set.
- [ ] **Step 2: Run** `uv run pytest tests/test_context.py tests/test_api.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** as specified.
- [ ] **Step 4: Run** the full Recommender suite and ruff. Expected: pass.
- [ ] **Step 5: Commit** `feat(recommender): want vector from favorite cuisines`.

---

### Task 6: Catalog `cuisine_photo` table and `GET /cuisines`

**Files:**
- Modify: `services/catalog/app/models.py`, `app/schemas.py`, `app/routes.py`
- Create: `services/catalog/migrations/versions/0003_cuisine_photo.py`, `services/catalog/tests/test_cuisines_api.py`

**Interfaces:**
- Produces: model `CuisinePhoto(cuisine: str primary key, photo_url, photo_credit, photo_credit_url: Text, all NOT NULL)` in schema `catalog`, table `cuisine_photo`. Migration `0003` (`down_revision = "0002"`) creates and drops it using `current_schema()` like `0002` (see D48: never touch the real schema in tests). `CuisineOut(cuisine: str, photo_url: str | None, photo_credit: str | None, photo_credit_url: str | None)`. `GET /cuisines` returns all 20 `Cuisine` values in vocabulary order, joined with any photo row (photo fields null when no row).

- [ ] **Step 1: Write failing tests** (throwaway schema, as `test_api.py`): `test_cuisines_lists_all_vocabulary_in_order` (20 items, no photos → photo fields null); `test_cuisines_include_photo_fields_when_present`; `test_cuisines_ignores_rows_for_unknown_cuisines`. Extend `test_migration_guard.py`/`test_models.py` patterns if they enumerate tables.
- [ ] **Step 2: Run** `cd services/catalog && uv run pytest tests/test_cuisines_api.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** model, migration, schema and route.
- [ ] **Step 4: Run** the full Catalog suite and ruff. Expected: pass.
- [ ] **Step 5: Commit** `feat(catalog): cuisine photos table and /cuisines`.

---

### Task 7: Seed step `apply_cuisine_photos`

**Files:**
- Modify: `services/catalog/app/seed/photos.py` (generalize the fetch)
- Create: `services/catalog/app/seed/apply_cuisine_photos.py`, `services/catalog/tests/seed/test_apply_cuisine_photos.py`

**Interfaces:**
- Consumes: Task 6 model. Existing `UnsplashProvider`, `Photo`, `_parse`, `_parse_photo`, `_credit_url`, `_is_api_url`, `PINNED_PHOTOS` logic keyed by `DishType`.
- Produces: in `photos.py`, a keyed generalization: `UnsplashProvider.photo_for_query(key: str, query: str, pinned_id: str | None = None) -> Photo | None` (same caching, rate-limit/unauthorized flags, validation and download ping as `photo_for`); `photo_for(dish_type)` delegates to it with `SEARCH_TERMS`/`PINNED_PHOTOS`, with no behavior change (existing tests stay green). New `CUISINE_SEARCH_TERMS: dict[Cuisine, str]` (default `"<cuisine> food"`, adjust for clarity, for example `"sushi"` for japanese is acceptable) and `PINNED_CUISINE_PHOTOS: dict[Cuisine, str] = {}` in `photos.py`. In `apply_cuisine_photos.py`: `apply_cuisine_photos(session: Session, provider: UnsplashProvider, only: Iterable[Cuisine] | None = None) -> ApplyCuisineReport` (upserts one row per cuisine that got a photo; cuisines that already have a row are skipped unless `--refresh`; `updated`, `skipped`, `refused` lists like `ApplyReport`), plus a CLI `python -m app.seed.apply_cuisine_photos [--dry-run] [--refresh]` modeled on `apply_photos.py` (exit 0 on full success, 2 on any skipped/refused or CliError; no key printed).

- [ ] **Step 1: Write failing tests** with a stub HTTP transport/provider (no network): `test_generic_fetch_matches_dish_type_behavior` (existing photos tests still pass); `test_apply_writes_one_row_per_cuisine`; `test_rerun_skips_existing_rows_and_fills_missing` (rate limit hits after 5 cuisines: report lists the rest as refused, 5 rows saved, exit code 2; a second run with the stub unlimited completes the other 15 without re-fetching the first 5); `test_failed_fetch_leaves_no_row_and_is_reported`; `test_dry_run_makes_no_request_and_no_write`; `test_missing_key_is_a_clean_cli_error` (message does not contain any key value).
- [ ] **Step 2: Run** `uv run pytest tests/seed -v`. Expected: FAIL.
- [ ] **Step 3: Implement** as specified; the credit URL, https and utm rules come from the reused helpers only.
- [ ] **Step 4: Run** the full Catalog suite and ruff. Expected: pass. Do NOT run the CLI against the real database or Unsplash in this task (that happens in Task 13 with the user's confirmation).
- [ ] **Step 5: Commit** `feat(catalog): seed one Unsplash photo per cuisine`.

---

### Task 8: Web types, API client, cuisine tile logic, learning notice

**Files:**
- Modify: `web/lib/types.ts`, `web/lib/api.ts`, `web/lib/helper-state.ts`, tests `web/lib/api.test.ts`, `web/lib/helper-state.test.ts`
- Create: `web/lib/cuisines.ts`, `web/lib/cuisines.test.ts`
- Delete: `web/lib/tiles.ts`, `web/lib/tiles.test.ts` (after Task 9 no longer imports them; delete in Task 9 if this task would break the build)

**Interfaces:**
- Produces types: `CuisineTile { cuisine: string; photo_url: string | null; photo_credit: string | null; photo_credit_url: string | null }`; `Profile.favorite_cuisines: string[]`; `SuggestionsOut.learning: "saved" | "failed" | "none"`.
- API: `api.catalog.cuisines(): Promise<CuisineTile[]>` (`GET /cuisines`); `api.profile.putFavoriteCuisines(cuisines: string[]): Promise<Profile>` (`PUT /profile/favorite-cuisines`, body `{cuisines}`).
- `cuisines.ts`: `cuisineLabel(c: string): string` (capitalized, underscores to spaces); `toggleCuisine(selected: string[], c: string): string[]`; `tileAsDish(t: CuisineTile): { name: string; photo_url; photo_credit; photo_credit_url }` so the shared `Photo` component renders it unchanged.
- Reducer: the `response` action sets `notice: "Your preference was not saved."` when the response has `learning === "failed"` and no notice is already set to something else; other values leave `notice` as it is.

- [ ] **Step 1: Write failing tests**: api paths and bodies (`/api/catalog/cuisines`, `/api/profile/profile/favorite-cuisines` with PUT); `cuisineLabel("rice_dish")`-style cases (`"georgian" → "Georgian"`); `toggleCuisine` add/remove, no duplicates; `tileAsDish` maps fields; reducer: response with `learning:"failed"` sets the notice, `"saved"`/`"none"` do not; the existing reducer tests keep passing (fixtures gain `learning`).
- [ ] **Step 2: Run** `cd web && npx vitest run lib/cuisines.test.ts lib/api.test.ts lib/helper-state.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npx vitest run && npm run typecheck`. Expected: pass.
- [ ] **Step 5: Commit** `feat(web): cuisine api, tile helpers and learning notice`.

---

### Task 9: Onboarding by cuisine

**Files:**
- Modify: `web/app/onboarding/page.tsx`
- Delete: `web/lib/tiles.ts`, `web/lib/tiles.test.ts`

**Interfaces:**
- Consumes: Task 8 (`api.catalog.cuisines`, `api.profile.putFavoriteCuisines`, `cuisineLabel`, `toggleCuisine`, `tileAsDish`).
- Behavior: step 1 title "Pick cuisines you love" with the 20 tiles (2 columns on phone, 4–5 on desktop via Tailwind responsive classes), same overlay-button pattern and `Photo` credit rules as the current dish tiles (no `<a>` inside `<button>`, inset focus ring); a tile without a photo shows the placeholder and stays selectable; at least 1 pick enables Continue, which calls `putFavoriteCuisines`; step 2 (ingredient exclusions) unchanged. "Use demo profile" selects `["italian", "japanese", "mexican"]` (those that exist in the loaded list), saves them with `putFavoriteCuisines` and fills the demo ingredient chips as before. `finish` still clears the stored session (new picks apply to the next session). Loading, empty ("No cuisines are available yet.") and error states use `ProblemBanner` with retry as today.

- [ ] **Step 1: Implement the page change** (no component tests in this project; logic lives in `lib/` and was tested in Task 8).
- [ ] **Step 2: Run** `cd web && npx vitest run && npm run typecheck && npm run build`. Expected: pass (`npm run build` was approved for subagents).
- [ ] **Step 3: Commit** `feat(web): onboarding picks cuisines`.

---

### Task 10: Settings shows cuisine picks and signed learned weights

**Files:**
- Modify: `web/app/settings/page.tsx`, `web/lib/settings.ts`, `web/lib/settings.test.ts`

**Interfaces:**
- Produces: `learnedPreferences(items)` keeps tags and restaurants but sorts by absolute weight descending (ties by value), so strong dislikes are visible; `learnedLabel` unchanged; a new `favoriteCuisineLabels(profile: Profile): string[]` returning `cuisineLabel` of each `favorite_cuisines`. Weights are displayed with a sign (`+0.25`, `−0.18`).
- Settings page: a "Favorite cuisines" section (list, remove action using `putFavoriteCuisines` with the item removed, "No favorite cuisines yet." empty state); the favorites (dishes) section stays; the learned list shows signed weights and a short note "Orders and 👍/👎 change these slowly."

- [ ] **Step 1: Write failing tests**: `learnedPreferences` ordering with negatives (a −1.2 weight sorts before +0.5, ties by value); `favoriteCuisineLabels`; a signed-weight formatter `formatWeight(0.25) === "+0.25"`, `formatWeight(-0.18) === "−0.18"` (U+2212), `formatWeight(0) === "0.00"`.
- [ ] **Step 2: Run** `npx vitest run lib/settings.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement** helpers and the page section.
- [ ] **Step 4: Run** `npx vitest run && npm run typecheck`. Expected: pass.
- [ ] **Step 5: Commit** `feat(web): settings show favorite cuisines and signed learned weights`.

---

### Task 11: Layout flag, provider and toggle

**Files:**
- Create: `web/lib/layout-flag.ts`, `web/lib/layout-flag.test.ts`, `web/lib/layout-view.tsx`, `web/components/LayoutToggle.tsx`
- Modify: `web/app/layout.tsx` (wrap in the provider like `TechViewProvider`), `web/components/AppShell.tsx` (render the toggle next to `TechToggle`)

**Interfaces:**
- Produces: `type Layout = "desktop" | "phone"`; `parseLayoutFlag(raw: string | null): Layout` (`"phone"` → phone, everything else including null and garbage → desktop); `LayoutViewProvider` and `useLayoutView(): { layout: Layout; setLayout: (l: Layout) => void }` persisting to `localStorage` key `df.layout` (same pattern and error handling as `tech-view.tsx`; default `desktop` before and without storage); `LayoutToggle` is a two-option control (`aria-pressed` buttons "Desktop" / "Phone") labelled "Layout".

- [ ] **Step 1: Write failing tests** for `parseLayoutFlag`: `"phone"`, `"desktop"`, `null`, `""`, `"PHONE"`, `"tablet"`, `"1"` (only exactly `"phone"` gives phone).
- [ ] **Step 2: Run** `npx vitest run lib/layout-flag.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement** the flag, provider, toggle and wiring.
- [ ] **Step 4: Run** `npx vitest run && npm run typecheck`. Expected: pass.
- [ ] **Step 5: Commit** `feat(web): layout flag and toggle`.

---

### Task 12: Desktop layout, phone layout kept

**Files:**
- Modify: `web/components/AppShell.tsx`, `web/app/page.tsx`, `web/components/DishCard.tsx` (only if card width needs it), `web/app/onboarding/page.tsx` and `web/app/settings/page.tsx` (container classes only), `web/app/globals.css` only if a token is needed

**Interfaces:**
- Consumes: Task 11 `useLayoutView()`.
- Behavior: `AppShell` sets `data-layout={layout}` on its root. Phone: exactly today's 390 px column and bottom tab bar (do not change those classes' output). Desktop: `max-w-[1200px]` container with horizontal padding; the Helper/Settings tabs move to the header (top navigation, same `aria-current` behavior, `nav` still labelled "Main"); the header still holds a single `h1`. The helper's suggestions list renders as a CSS grid with one column per card (`grid-cols-1` on small screens, `md:grid-cols-2`, `xl:grid-cols-3` when 3 cards; use the count to pick columns), the session strip and reasoning slips keep working; the question card, rephrase and exhausted blocks are width-capped (`max-w-xl`) and left-aligned. Onboarding grid and settings use wider, readable containers on desktop. Differences come from Tailwind variants on `data-layout` (for example `group-data-[layout=desktop]:`) or a small `layoutClass(layout, phone, desktop)` helper, not duplicated components. No logic changes in card handlers.

- [ ] **Step 1: Write failing test** for any pure helper added (for example `layoutClass` returns the phone string for `"phone"` and the desktop string otherwise, and `columnsFor(count: number): string` returns grid column classes for 1, 2, 3 and 4 cards); skip if no helper is added.
- [ ] **Step 2: Implement** the shell and helper page changes.
- [ ] **Step 3: Run** `npx vitest run && npm run typecheck && npm run build`. Expected: pass; confirm in the built CSS that both the phone and desktop classes exist (grep the `.next` CSS for `390px` and `1200px`).
- [ ] **Step 4: Commit** `feat(web): desktop layout with cards in a row, phone layout kept`.

---

### Task 13: Docs, spec changes, hand-test notes

**Files:**
- Modify: `docs/spec.md` (FR1, FR4, §3 signals table and the thumbs row), `docs/decisions.md` (add D54), `docs/plan.md` (new "M5b" section with ticked items and a pending hand test), `README.md` (new endpoints `POST /profile/nudges`, `PUT /profile/favorite-cuisines`, `GET /cuisines`, the `apply_cuisine_photos` seed step and its env var, the layout toggle)

**Interfaces:**
- Consumes: the final names from Tasks 1–12 (check `git log` and the code, do not guess).
- D54 records: steps 0.06 / 0.04 / 0.02, clamp ±2, why 4 thumbs ≈ 1 order, symmetric squash and the ±0.3 bound, `favorite_cuisine` type and centroid want vector, cuisine photos table (refines D47/D49), layout toggle, approach B rejected (no thumb log).
- Spec edits: FR1 "favorite cuisines and persistent exclusions"; FR4 "👍/👎 update session intent and also nudge long-term weights slightly (cuisine, dish type, ingredients, bounded); thumbs alone never create bans"; signals table 👍/👎 scope becomes "Session + long-term (small)". The old M5 design doc (`docs/superpowers/specs/2026-12-06-m5-ui-design.md`) is history and is not edited; its "no desktop layout" non-goal is superseded by D54.
- Hand test (pending, needs the user's confirmation before anything starts): record the exact steps in `docs/plan.md` M5b: `uv run python -m app.seed.apply_cuisine_photos --dry-run`, then the real run with `UNSPLASH_ACCESS_KEY` in the environment; start the stack; onboarding with cuisine tiles; helper in both layouts; a series of 👎 on one cuisine and check its weight falling in Settings; "Reset demo profile" clears the cuisine picks. Leave these items unticked until the user runs them.

- [ ] **Step 1: Make the doc edits.**
- [ ] **Step 2: Run** the full suites once: `cd services/profile && uv run pytest -q`, same for `catalog` and `recommender`, `cd libs/common && uv run pytest -q` if it has tests, `cd web && npx vitest run && npm run typecheck`. Expected: all pass; report the counts in the commit body.
- [ ] **Step 3: Commit** `docs: M5b decisions (D54), spec and plan updates`.
