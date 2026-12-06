# M4 design: feedback, Never show and orders

Authority: `docs/spec.md` (§3 signals, §4 order flow, §5 feedback, FR4, FR8–FR11, NFR1, NFR3). Roadmap: `docs/plan.md` M4.
Builds on M2 (filtering, scoring, no repeats) and M3 (agent, session `tag_weights`/`want_vec`).

## Intent

Close the loop: a user reacts to suggestions (👍/👎), can permanently hide something (Never show), places a mock order, and later sessions reflect what they ordered. The point is that feedback visibly changes what comes next without ever weakening the safety guarantee that exclusions are always applied (NFR1).

**Done when:** one integration test runs suggest → feedback → new suggestions → order → preferences changed.

## Goals

- 👍/👎 change the current session only (FR4).
- Never show saves a ban in Profile and applies from the next request (FR8).
- A mock order is checked, saved, and updates long-term preferences in one Profile transaction (FR9).
- When no candidates remain, the user can relax session preferences.

## Non-goals

- No change to the agent prompt or its cost (my call: score changes carry the feedback; revisit in M6 if quality is weak).
- Novelty term stays `W_NOVELTY = 0.0`; favorites are not changed; negative long-term weights stay clamped to 0 (M2 behavior).
- No decayed order history, no order listing UI endpoint, no session `status` change on order.
- `USER_ID = 1` stays hard-coded. No UI (M5).

## Anti-goals

- A plain 👎 must never create a ban. Relax must never touch Profile bans or hated ingredients.
- A Profile failure must never produce an order or ban silently, and never potentially unsafe results (fail closed, 503 `UNAVAILABLE`).

## Approaches considered

1. **Deterministic feedback (chosen).** Thumbs change the score only; orders add capped weight steps. No cost increase, loop testable without an LLM. Trade-off: the agent cannot reason about why something was disliked.
2. Feedback history in the agent prompt. Better on subtle feedback, but the prompt grows per thumb, pushes cost past the $0.01 target, and tests need LLM stubs. Can be added later as a prompt-only change.
3. Orders as a timestamped history with read-time decay. Preferences fade naturally, but needs a schema change and read-time logic; too much for M4.

"Relax" scope (user's decision, option A): clear only this session's soft constraints; Profile bans stay.

## Design

### Recommender API (all lock the session row like M3 routes; any exception before commit writes nothing)

- `POST /sessions/{id}/feedback` body `{dish_id: int, rating: "up"|"down"}` → `SuggestionsOut` with 3 new suggestions (or `exhausted`). `dish_id` must be in the session's `shown_dish_ids`, else a 4xx `DomainError`.
  - Rocchio: `want_vec += α·dish_vec` (up) or `-= β·dish_vec` (down), then L2-normalize. If `want_vec` is None: up sets it to the dish vector; down leaves it None. If normalization gives a zero or non-finite vector, keep the old one.
  - Tag weights: each of the dish's tags moves by `±TAG_STEP` in the session `tag_weights`, clamped to [-1.0, 1.0].
  - Event `feedback` with `{dish_id, rating}`. Then runs the agent as in `/suggestions` with no free text.
  - Constants (builder may tune, keep in one place): `α = β = 0.4`, `TAG_STEP = 0.5`.
- `POST /sessions/{id}/never-show` body `{dish_id: int, scope: "restaurant"|"dish"|"ingredient", ingredient?: str}` → `SuggestionsOut` (3 new). `dish_id` must be shown in the session. For `ingredient`, the value must be one of the dish's ingredient tags (the Profile `Ingredient` vocabulary value); otherwise 4xx. The Recommender calls Profile `POST /profile/hard-prefs` with source `feedback` (value = restaurant id, dish id or ingredient). A 409 (ban already exists) counts as success. Any other Profile failure → 503, nothing committed. Event `never_show`. The following suggestions run reads Profile fresh (as every request does), so the ban applies at once.
- `POST /sessions/{id}/orders` body `{dish_id: int}` → `{order_id, dish_id}` (201).
  1. `dish_id` must be in `shown_dish_ids`.
  2. Still eligible: fetch current Profile, build the exclusion context, and require `filter_mask` to pass for that dish (the single place exclusion logic lives). Session tags are not re-checked (the user chose it). Ineligible → 4xx `DomainError`.
  3. Fetch canonical dish data (id, restaurant id, tags) from Catalog; the request body is never trusted for it.
  4. Call Profile `POST /profile/orders`. Failure → 503, no event written.
  5. Event `order` with `{dish_id, order_id}`.
- `POST /sessions/{id}/relax` → `SessionOut`. Clears `required_tags`, `excluded_tags` and all negative `tag_weights`. Keeps `preferred_tags`, positive weights, `want_vec` and `shown_dish_ids` (no repeats still hold). Event `relax`. The UI then calls `/suggestions`. (My call: excluded tags are also session-level, so they count as relaxable.)
- The exhausted message wording gains a mention that preferences can be relaxed. `exhausted: true` is the UI's signal.

### Profile API

- `POST /profile/orders` body `{dish_id: int, restaurant_id: int, tags: list[str]}` → 201 `{id, dish_id, created_at}`. Tags validated against the vocabulary (same rules as tag preferables). In one transaction: ensure the user, insert `Order(mock=true)`, and upsert tag preferables and the restaurant preferable by `+ORDER_STEP`, capped at `ORDER_CAP`. Any failure rolls everything back. Profile does not call Catalog (references are IDs only).
- Constants (builder may tune; keep in one place): `ORDER_STEP = 0.25`, `ORDER_CAP = 2.0`. Repeat orders of the same dish stay bounded by the cap.
- `POST /profile/reset` already deletes orders and preferables.

### Recommender client

`ProfileClient` gains write methods (`add_hard_pref`, `create_order`) using the same timeout and error mapping as `profile()`; network and 5xx errors map to `UnavailableError`. `CatalogClient` gains (or reuses) a single-dish fetch.

### Web proxy

The existing `/api/recommender/...` proxy already forwards these paths; no change expected. Confirm during the plan.

## Testing

- Unit: Rocchio update (up/down, None start, zero vector, normalization), tag-weight clamping, relax clearing rule.
- Profile: order endpoint (weights created and incremented, cap respected, invalid tags rejected, transaction rolls back on failure), reset removes orders.
- Recommender routes with fake Profile/Catalog clients: not-shown dish rejected; ineligible dish rejected; Profile failure → 503 and no event; ban applies to the next suggestions; 👎 creates no ban; relax leaves bans.
- Property test (NFR1) extended: after a never-show, no returned dish matches the ban.
- Integration test (the "done when"): suggest → 👎 → new suggestions without the disliked dish → never-show → order → Profile weights changed.

## Left to the builder

Exact schema names beyond those above, module placement (a `feedback.py` for the pure Rocchio and weight math is suggested), constant tuning, error codes (use existing `DomainError`/`UnavailableError`), and README/D-number decision record (next is D52).
