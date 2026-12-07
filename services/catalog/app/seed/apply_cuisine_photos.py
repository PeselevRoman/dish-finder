"""CLI: ``python -m app.seed.apply_cuisine_photos [--dry-run] [--refresh]``.

Fetches one Unsplash photo per cuisine and upserts it into ``catalog.cuisine_photo``. Cuisines
that already have a row are skipped unless ``--refresh``. A rate limit part-way keeps the rows
fetched so far; run again later to fill the rest. ``--dry-run``: no Unsplash request, no write.
Needs ``UNSPLASH_ACCESS_KEY`` and ``DATABASE_URL``.
"""

import argparse
import os
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

import httpx
from dish_common.db import make_engine, session_scope
from dish_common.vocabulary import Cuisine
from sqlalchemy import Engine, select
from sqlalchemy.exc import DBAPIError, OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.models import CuisinePhoto
from app.seed import photos as photos_module
from app.seed.__main__ import CliError
from app.seed.photos import Photo, UnsplashProvider


class CuisinePhotoProvider:
    """What the seed step needs from a provider (UnsplashProvider satisfies it)."""

    rate_limited: bool
    unauthorized: bool

    def photo_for_query(self, key: str, query: str, pinned_id: str | None = None) -> Photo | None:
        raise NotImplementedError


@dataclass
class ApplyCuisineReport:
    updated: list[Cuisine] = field(default_factory=list)  # row written
    unchanged: list[Cuisine] = field(default_factory=list)  # already had a row, not refreshed
    skipped: list[Cuisine] = field(default_factory=list)  # fetch failed; no row written
    refused: list[Cuisine] = field(default_factory=list)  # key rejected or rate limited


def _wanted(only: Iterable[Cuisine] | None) -> list[Cuisine]:
    chosen = None if only is None else set(only)
    return [c for c in Cuisine if chosen is None or c in chosen]


def _existing(session: Session) -> set[str]:
    return set(session.scalars(select(CuisinePhoto.cuisine)))


def apply_cuisine_photos(
    session: Session,
    provider: CuisinePhotoProvider,
    only: Iterable[Cuisine] | None = None,
    *,
    refresh: bool = False,
) -> ApplyCuisineReport:
    """Upsert one photo row per cuisine that got a photo; flushes only.

    Use inside ``session_scope(engine)``. A cuisine without a photo gets no row.
    """
    report = ApplyCuisineReport()
    have = set() if refresh else _existing(session)
    for cuisine in _wanted(only):
        if cuisine.value in have:
            report.unchanged.append(cuisine)
            continue
        photo = provider.photo_for_query(
            f"cuisine:{cuisine.value}",
            photos_module.CUISINE_SEARCH_TERMS[cuisine],
            photos_module.PINNED_CUISINE_PHOTOS.get(cuisine),
        )
        if photo is None:
            refused = provider.rate_limited or provider.unauthorized
            (report.refused if refused else report.skipped).append(cuisine)
            continue
        session.merge(
            CuisinePhoto(
                cuisine=cuisine.value,
                photo_url=photo.url,
                photo_credit=photo.credit,
                photo_credit_url=photo.credit_url,
            )
        )
        report.updated.append(cuisine)
    session.flush()
    return report


def default_photo_provider() -> UnsplashProvider:
    key = os.environ.get("UNSPLASH_ACCESS_KEY")
    if not key:
        raise CliError("UNSPLASH_ACCESS_KEY is not set; it is needed to fetch the cuisine photos")
    return UnsplashProvider(key, httpx.Client(timeout=10))


def _check_schema(engine: Engine) -> None:
    try:
        with engine.connect() as conn:
            conn.execute(select(CuisinePhoto).limit(0))
    except (OperationalError, ProgrammingError) as exc:
        raise CliError(
            "cannot use the catalog schema; check DATABASE_URL and run `alembic upgrade head`"
        ) from exc


def _run(
    argv: list[str] | None,
    engine_factory: Callable[[], Engine] | None,
    photo_provider_factory: Callable[[], CuisinePhotoProvider] | None,
) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.seed.apply_cuisine_photos", description=__doc__.split("\n\n")[0]
    )
    parser.add_argument("--dry-run", action="store_true", help="no Unsplash request, no write")
    parser.add_argument("--refresh", action="store_true", help="refetch cuisines with a photo")
    args = parser.parse_args(argv)

    try:
        engine = (engine_factory or make_engine)()
    except RuntimeError as exc:  # DATABASE_URL unset; message names no secret
        raise CliError(str(exc)) from exc
    try:
        _check_schema(engine)
        if args.dry_run:
            with Session(engine) as session:  # read-only
                have = set() if args.refresh else _existing(session)
            todo = [c for c in Cuisine if c.value not in have]
            print(f"dry run: nothing requested, nothing written; would fetch {len(todo)} cuisines")
            for cuisine in todo:
                print(f"  {cuisine.value}")
            return 0
        provider = (photo_provider_factory or default_photo_provider)()
        try:
            with session_scope(engine) as session:
                report = apply_cuisine_photos(session, provider, refresh=args.refresh)
        except DBAPIError as exc:  # rolled back by session_scope; no SQL or parameters shown
            raise CliError(
                f"database error while saving photos ({type(exc).__name__}); nothing was changed"
            ) from exc
        finally:
            close = getattr(provider, "close", None)
            if close is not None:
                close()
    finally:
        engine.dispose()
    for cuisine in report.updated:
        print(f"{cuisine.value}: photo saved")
    for cuisine in report.unchanged:
        print(f"{cuisine.value}: already has a photo; kept")
    for cuisine in report.skipped:
        print(f"{cuisine.value}: photo could not be fetched; no row written")
    for cuisine in report.refused:
        print(f"{cuisine.value}: rate limited / key rejected; no row written")
    return 2 if report.skipped or report.refused else 0


def main(
    argv: list[str] | None = None,
    *,
    engine_factory: Callable[[], Engine] | None = None,
    photo_provider_factory: Callable[[], CuisinePhotoProvider] | None = None,
) -> int:
    try:
        return _run(argv, engine_factory, photo_provider_factory)
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
