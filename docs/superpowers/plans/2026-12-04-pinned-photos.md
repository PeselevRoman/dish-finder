# Pinned Unsplash photos Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a dish type be tied to one specific, hand-picked Unsplash photo (by photo ID) instead of the automatic search, keep that choice across reseeds, and apply it to the existing database without a full reseed.

**Architecture:** `services/catalog/app/seed/photos.py` gains a `PINNED_PHOTOS` table (dish type to Unsplash photo ID, empty for now) and the provider fetches a pinned photo with `GET /photos/{id}` instead of searching. A small command applies the pinned photos to the existing database rows.

**Tech Stack:** Python 3.12, httpx (`MockTransport` in tests), SQLAlchemy 2, pytest.

**Spec:** the user's decision in conversation (2026-12-04): "permanent pinned photo", reason: the automatic search for `pizza` found nothing usable, so the 5 pizza dishes have no photo. Related: D47 (photos), NFR8 (attribution) in `docs/spec.md`, the previous plan `docs/superpowers/plans/2026-12-04-m1-finish.md` (its Unsplash rules and Global Constraints still apply).

## Global Constraints

- Unsplash rules from the previous plan stay binding: hotlink the returned `urls.regular`; credit text `Photo by {user.name} on Unsplash`; profile link with `?utm_source=dish_finder&utm_medium=referral` (append with `&` if a query exists); one download-ping to `links.download_location` per used photo; the key is only ever sent in the `Authorization: Client-ID <key>` header to `https://api.unsplash.com`, never logged, printed or put in an exception; the existing latch on 401/403/429 applies to the new requests too.
- A photo ID is placed in a URL path, so it must be validated against `^[A-Za-z0-9_-]{6,20}$` when the table is built or used (anything else raises `ValueError`).
- Tests never call Unsplash (use `httpx.MockTransport`) and never write to the real database (throwaway temp schemas only). Never print or read `.env`.
- No migration, no change to `/snapshot`, no change to the Bedrock code.

## Calls to review (mine, not yet approved)

1. **Fallback:** if a pinned photo cannot be fetched (deleted on Unsplash, 404, bad JSON), the provider logs a fixed message (class name only) and falls back to the normal search for that dish type, instead of leaving the type without a photo.
2. **Apply command:** `python -m app.seed.photos apply` updates ONLY the three photo columns (`photo_url`, `photo_credit`, `photo_credit_url`) of the dishes whose `dish_type` tag is a pinned type, in one transaction; it needs `UNSPLASH_ACCESS_KEY` and `DATABASE_URL`; `--dry-run` shows what it would change without any request or write; it runs the same database preflight as the seed CLI. It makes 2 Unsplash requests per pinned type.
3. **The pizza pin:** the user supplied the photo link `https://unsplash.com/photos/a-slice-of-pizza-with-melted-cheese-being-lifted-RqciGS0ypi0` (2026-12-04), so `PINNED_PHOTOS` ships with exactly one entry: `DishType.pizza: "RqciGS0ypi0"` (the ID is the last 11 characters of the link). Implementers still never call Unsplash; the controller asks the user before the real `apply`.

## Task 1: Pinned photos in the provider and an apply command

**Files:**
- Modify: `services/catalog/app/seed/photos.py` (table, validation, pinned fetch, fallback)
- Create: `services/catalog/app/seed/apply_photos.py` (apply logic and CLI entry; or add `apply` under `photos.py` as `python -m app.seed.photos apply` if that fits the existing module layout better: state which you chose)
- Test: `services/catalog/tests/seed/test_photos.py`, `services/catalog/tests/seed/test_apply_photos.py`

**Interfaces:**
- Produces: `PINNED_PHOTOS: dict[DishType, str] = {}`; `validate_photo_id(photo_id: str) -> str` (returns it or raises `ValueError`); `UnsplashProvider.photo_for(dish_type)` uses the pinned ID when present: `GET https://api.unsplash.com/photos/{id}` with the same headers as the search, then builds the same `Photo` from `urls.regular`, `user.name`, `user.links.html`, `links.download_location` and pings once; a pinned fetch that fails falls back to the search; results are cached per dish type as before.
- Produces: `apply_pinned_photos(session: Session, provider: PhotoProvider, only_types: Iterable[DishType] | None = None) -> ApplyReport` (counts of dishes updated per dish type; only types that have a photo are touched; dishes of other types and all other columns are untouched; all-or-none photo fields; one transaction supplied by the caller's session scope) and a CLI `python -m app.seed.photos apply [--dry-run]` wiring it to the environment (`UNSPLASH_ACCESS_KEY`, `DATABASE_URL`) with the same one-line error style and exit code 2 as the seed CLI (missing key, database not migrated, nothing pinned: message "no pinned photos configured", exit 0).

- [ ] **Step 1: Write failing tests:** (add `test_pizza_is_pinned_to_the_chosen_photo_id`: `PINNED_PHOTOS[DishType("pizza")] == "RqciGS0ypi0"`, it passes `validate_photo_id`, and it is the only entry), plus: `test_pinned_type_fetches_photo_by_id_not_search` (the request path is `/photos/<id>`, no `/search/photos` call for that type), `test_pinned_photo_builds_same_credit_and_utm`, `test_one_download_ping_per_pinned_photo`, `test_pinned_fetch_failure_falls_back_to_search` (404 then a search result), `test_rate_limit_latches_for_pinned_requests`, `test_invalid_photo_id_is_rejected` (path traversal like `../x`, spaces, too short/long, unicode), `test_pinned_request_uses_only_api_unsplash_host_and_key_not_logged`, `test_apply_updates_only_photo_columns_of_pinned_types` (temp schema with dishes of two types: only the pinned type's three photo columns change; every other column and the other type's dishes are byte-identical), `test_apply_is_one_transaction_and_rolls_back_on_error`, `test_apply_dry_run_makes_no_request_and_no_write`, `test_apply_without_pins_reports_nothing_to_do`, `test_apply_cli_exits_2_when_database_not_migrated_or_key_missing`.
- [ ] **Step 2: Run to verify failure:** `cd services/catalog && uv run --env-file ../../.env pytest tests/seed/test_photos.py tests/seed/test_apply_photos.py -q` → FAIL.
- [ ] **Step 3: Implement** as specified; reuse the existing request/ping helpers and the existing host check; do not duplicate them.
- [ ] **Step 4: Verify:** the full services/catalog suite passes (`--env-file ../../.env`), ruff clean, no `t_*` schemas left, the real `catalog.dish` still has 11 columns and 1,000 rows (read-only check). Do NOT run the apply command for real and do NOT call Unsplash.
- [ ] **Step 5: Commit:** `feat(seed): pinned Unsplash photos and an apply command`.

## Task 2: Docs

**Files:** `docs/decisions.md` (D49), `README.md`, `docs/plan.md`

- [ ] D49: dish types can be pinned to a chosen Unsplash photo (why: the automatic search can return nothing or a poor photo; fallback to search; the apply command; the same attribution rules). README: a short "Pinning a photo" section (find the photo page on Unsplash, the ID is the last part of its URL after the final hyphen, add `DishType.x: "<id>"` to `PINNED_PHOTOS`, run `python -m app.seed.photos apply --dry-run` then `apply`; demo limit: 2 requests per pinned type). Plan: a follow-up line noting pinned photos exist and the `pizza` pin is waiting for the user's photo link.
- [ ] Verify: README commands exist in the code; `git diff --stat` shows only docs.
- [ ] Commit: `docs: pinned photos (D49)`.
