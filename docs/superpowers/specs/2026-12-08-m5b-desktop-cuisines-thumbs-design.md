# M5b design: desktop layout, cuisine onboarding, thumbs that slowly teach

Authority: `docs/spec.md` (§3 user flow, FR1, FR2, FR4, NFR1, NFR8). Builds on M5 (`docs/superpowers/specs/2026-12-06-m5-ui-design.md`), same branch `feat/m5-ui`.
Spec changes this design requires: FR1 (onboarding picks cuisines), FR4 and the signals table in §3 (thumbs now also nudge long-term weights), and the M5 non-goal "no desktop layout".

## Intent

The user clicked through M5 and asked for three fixes. The demo runs on a laptop, so:

1. **Desktop layout.** The phone column wastes the screen. Cards go side by side. The phone look must not be discarded (the user may come back to it).
2. **Cuisine onboarding.** Choosing cuisines is a better first question than choosing specific dishes. Each cuisine gets an Unsplash picture.
3. **Thumbs teach slowly.** A 👍/👎 should slightly move long-term weights. A person who keeps rejecting a kind of dish may have a hidden bias against it, and the system should pick that up over time.

**Done when:** onboarding shows 20 cuisine tiles with photos and credits; the helper shows its cards in a row on a laptop screen and can switch back to the phone column; repeated 👎 on one cuisine measurably lowers that cuisine's rank over many sessions while a single thumb barely changes anything; Settings show the learned weights.

## Goals

- Desktop layout as the default, phone layout selectable with a toggle next to the Tech view toggle, remembered in the browser.
- Onboarding step 1 is a grid of the 20 cuisines in the vocabulary, one Unsplash photo each, with the NFR8 credit rules.
- A thumb writes small long-term nudges for the dish's cuisine, dish type and ingredients, bounded so they stay small next to ordering.
- Thumb-learned weights are visible in Settings with the other learned preferences.

## Non-goals

- No new exclusion logic. A thumb still never bans anything (FR4 / NFR1 unchanged).
- No time decay, no event log of thumbs (see Approaches, B).
- No per-restaurant or per-dish nudge from thumbs (the user chose cuisine, dish type, ingredients).
- No change to the agent, its prompt (`m3-v2`) or Rocchio / session weights.
- No login or multi-user.

## Anti-goals

- A thumb must never be able to outweigh a favorite, an order or the semantic ordering. The long-term term in scoring stays bounded.
- A failed learning write must not break the session thumb, and must not look like success: show a small notice.
- Deleting the phone styles, or making the desktop layout the only one, counts as a failure.

## Decisions (the user's)

- Desktop: cards horizontal, phone view kept and switchable.
- Onboarding by cuisine, with a picture per cuisine from Unsplash.
- Thumbs change long-term weights slightly. The change must be small compared with ordering.
- Order of strength per thumb: **cuisine > dish type > ingredients** (ingredients smallest).
- Weights are floored at **−2** (ceiling +2, as for orders).
- Approach A for storage: nudge the weights directly. Same branch (`feat/m5-ui`).

## Approaches considered

- **A. Nudge `preferables` weights directly (chosen).** Reuses the mechanism orders already use; visible in Settings; one new Profile endpoint. No history of single thumbs.
- B. Log every thumb and compute the bias at scoring time. Auditable and allows decay, but needs a new table and a new scoring path. Too much for this deadline.

## Design

### 1. Thumbs nudge long-term weights

**Steps per thumb** (👍 positive, 👎 negative; my starting values, to be tuned in M6):

| Tag group | Step |
|---|---|
| cuisine | 0.06 |
| dish_type | 0.04 |
| ingredient (each ingredient of the dish) | 0.02 |

Weights are clamped to [−2, +2]. For scale: an order adds 0.25 to every tag of the dish, so about 4 thumbs on one cuisine equal one order; reaching the floor takes about 33 👎 on one cuisine. Other tag groups (diet, spice, price and so on) are not touched.

**Storage.** Same table and `type="tag"` rows as orders (value `cuisine:italian`, `dish_type:pizza`, `ingredient:basil`), so one row per tag holds the combined effect of orders and thumbs. Settings already lists them.

**Profile API (new):** `POST /profile/nudges` with `{tags: [{tag: str, delta: float}]}`; one transaction; each row is upserted with `weight = clamp(weight + delta, -2, 2)` (SQL `greatest/least`, like `_raise_weight`). Validates `|delta| <= 0.1` and at most 40 tags per call, to keep the endpoint from becoming a general weight setter. Returns 204. Lives next to `orders.py` (new `nudges.py`).

**Recommender.** After the existing feedback logic (session intent, Rocchio, tag weights, Never show untouched), `feedback` calls the Profile client `nudge(tags, sign)` with the shown dish's tags. Constants `THUMB_STEP = {"cuisine": 0.06, "dish_type": 0.04, "ingredient": 0.02}` live in `feedback.py`. If the call fails, the thumb still succeeds and the response carries `learning: "failed"`; the web shows a small dismissible notice ("Your preference was not saved"). Never retried automatically. `learning: "saved"` otherwise. (Writes are not idempotent; no retry button.)

**Scoring.** `_long_term` in `services/recommender/app/search.py` currently drops negatives (`np.maximum(x, 0)`) and squashes with `x/(1+x)`. Change to a symmetric squash `x/(1+|x|)`, which maps to (−1, 1). `W_LONG_TERM` stays 0.3, so long-term learning moves a dish's score by at most ±0.3 against cosine similarity (range about 1), session tag weights (±0.5 per tag) and `W_PREFERRED`. Learned dislikes now lower ranking; they never exclude. Existing M2 tests that assert the clamp change to assert the symmetric behavior; add one that proves a negative weight lowers a dish below an otherwise equal one and that it stays eligible (`filter_mask` unchanged).

### 2. Cuisine onboarding

- **Photos.** New Catalog table `cuisine_photo` (cuisine, photo_url, photo_credit, photo_credit_url; Alembic migration, tested with throwaway schemas as before) and `GET /cuisines` returning all 20 cuisines in vocabulary order with photo fields (nullable when missing). New seed step `python -m app.seed.apply_cuisine_photos`, modeled on `apply_photos.py`: one Unsplash search per cuisine with a search term such as "<cuisine> food", a download ping per photo (about 40 requests, under the demo limit of 50 per hour; if the limit is hit the step stops and reports, and a rerun fills the rest), `PINNED_CUISINE_PHOTOS` for hand-picked replacements, same https/utm/credit-URL validation as `photos.py` (reuse, do not copy). Needs `UNSPLASH_ACCESS_KEY` (never printed or logged). Refines D47/D49.
- **Profile.** Cuisine picks are stored as `preferables` with `type="favorite_cuisine"`, value = cuisine name, weight 1.0. A separate type keeps them apart from thumb and order weights (`tag` rows), so a 👍 cannot turn a tag weight into a "favorite". The builder checks whether the endpoint or schema validates `type` and extends it. Settings lists them with a remove action (same pattern as favorites).
- **Want vector.** `want_vector` in `services/recommender/app/context.py` takes the favorite dish rows and, for each `favorite_cuisine`, one centroid of the embeddings of that cuisine's dishes, then averages all of them with equal weight and L2-normalizes. Favorites and cuisines both work; with neither it returns None, as today. A cuisine with no dishes in the index is skipped.
- **Web.** `/onboarding` step 1 shows the 20 tiles from `GET /cuisines` (replaces `pickTiles`; `web/lib/tiles.ts` is deleted if unused), at least 1 pick required, saved to Profile as above. Tiles use the shared `Photo` component, so credit, "Illustrative photo" and the placeholder follow the existing rule. Step 2 (exclusions) and the "Use demo profile" shortcut stay; the shortcut now picks a few cuisines. Dish favorites remain editable in Settings.
- Existing demo data: "Reset demo profile" clears the new rows too.

### 3. Desktop layout

- **Toggle.** "Desktop / Phone" next to the Tech view toggle, stored in `localStorage` (`df.layout`, default `desktop`), implemented like `tech-flag` (pure helper in `web/lib/`, unit-tested).
- **Desktop.** `AppShell` becomes a wide container (about 1200 px max). The top tabs replace the bottom tab bar. The helper shows the 2–3 `DishCard`s in a row (CSS grid, one column per card, responsive down to one column on narrow screens), and the session strip and reasoning slip sit above or beside the row. Onboarding tiles use a wider grid. Settings and order pages use a centered column of readable width.
- **Phone.** The current 390 px layout, unchanged in behavior, selected by the toggle.
- **How.** One component tree, two layout modes driven by a layout value set on the shell root (data attribute or class). Layout differences are Tailwind variants / CSS, not duplicated components, so there is one set of card logic. The phone styles remain in place and are exercised by the toggle.

### Docs

- `docs/spec.md`: FR1 (cuisine picks), FR4 and the signals table (👍/👎 also nudge long-term weights, bounded; never ban), M5 non-goal removed.
- `docs/decisions.md`: D54 for this design (steps, cap, symmetric squash, `favorite_cuisine`, cuisine photos, layout toggle).
- `docs/plan.md`: add an "M5b" section. README: new endpoints and the cuisine photo seed step.

## Constraints

- NFR1: exclusions stay in `filter_mask`; this work adds none and removes none. Tests prove a heavily disliked cuisine is still returned when nothing else is eligible.
- NFR8 / D47: photo credit linked to the photographer, https only, utm params, "Illustrative photo".
- Profile and Recommender stay separate services (writes go through the Profile client; the web never calls Profile for nudges).
- Seed and photo steps: never read or print `.env`; the Unsplash key is read from the environment only.
- Web CI (typecheck, build) and the Python suites stay green. Tuning numbers are constants in one place.

## Testing

- Profile: nudge endpoint (upsert, clamp at ±2, validation limits, orders and nudges on the same row).
- Recommender: thumb calls the nudge with the right tags and signs; failure gives `learning: "failed"` and the thumb still works; scoring symmetric squash (negative lowers rank, stays eligible, max effect ±0.3); `want_vector` with cuisines only, favorites only, both, none.
- Catalog: `GET /cuisines` shape and ordering; cuisine photo validation (https, credit URL); seed step with a stubbed Unsplash client (no network).
- Web (Vitest): layout flag helper; cuisine tile logic; reducer handling of `learning: "failed"`.
- Hand test at the end (needs the stack and the Unsplash key; the user confirms before anything starts): onboarding with cuisine tiles, helper in both layouts, a series of 👎 on one cuisine shows its weight falling in Settings and its dishes ranking lower.

## Left to the builder

File layout, exact Tailwind classes and breakpoints, tile copy, search terms for the cuisine photos, how the Settings list labels cuisine picks and thumb-learned weights, the `learning` field's placement in the response schema (keep it typed on both sides), and the migration number.
