"""CLI: ``python -m app.seed.apply_photos [--dry-run]``.

Fetches the pinned Unsplash photos (``PINNED_PHOTOS``) and writes ONLY the three photo columns of
the dishes of those dish types, in one transaction. ``--dry-run`` shows what would change: no
Unsplash request, no write. Needs ``UNSPLASH_ACCESS_KEY`` and ``DATABASE_URL``.
"""

import argparse
import os
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

import httpx
from dish_common.db import make_engine, session_scope
from dish_common.vocabulary import DishType
from sqlalchemy import Engine, func, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models import Dish, DishTag
from app.seed import photos as photos_module
from app.seed.__main__ import CliError, _preflight
from app.seed.photos import PhotoProvider, UnsplashProvider


@dataclass
class ApplyReport:
    updated: dict[DishType, int] = field(default_factory=dict)  # dishes updated per dish type
    skipped: list[DishType] = field(default_factory=list)  # pinned fetch failed
    refused: list[DishType] = field(default_factory=list)  # key rejected or rate limited


def _of_type(dish_type: DishType):
    return select(DishTag.dish_id).where(
        DishTag.group == "dish_type", DishTag.value == dish_type.value
    )


def _pinned_types(only_types: Iterable[DishType] | None) -> list[DishType]:
    wanted = None if only_types is None else set(only_types)
    return [t for t in photos_module.PINNED_PHOTOS if wanted is None or t in wanted]


def apply_pinned_photos(
    session: Session, provider: PhotoProvider, only_types: Iterable[DishType] | None = None
) -> ApplyReport:
    """Set the photo of every dish of a pinned type that got a photo; flushes only.

    Use inside ``session_scope(engine)``: one commit on success, full rollback on any error.
    A dish gets all three photo fields; no other column is touched.
    """
    report = ApplyReport()
    for dish_type in _pinned_types(only_types):
        photo = provider.photo_for(dish_type)
        if photo is None:
            refused = provider.rate_limited or provider.unauthorized
            (report.refused if refused else report.skipped).append(dish_type)
            continue
        result = session.execute(
            update(Dish)
            .where(Dish.id.in_(_of_type(dish_type)))
            .values(
                photo_url=photo.url, photo_credit=photo.credit, photo_credit_url=photo.credit_url
            )
        )
        report.updated[dish_type] = result.rowcount
    session.flush()
    return report


def count_dishes(session: Session, only_types: Iterable[DishType] | None = None) -> dict:
    """Read-only: how many dishes each pinned type would update."""
    return {
        t: session.scalar(select(func.count()).select_from(Dish).where(Dish.id.in_(_of_type(t))))
        or 0
        for t in _pinned_types(only_types)
    }


def default_photo_provider() -> PhotoProvider:
    key = os.environ.get("UNSPLASH_ACCESS_KEY")
    if not key:
        raise CliError("UNSPLASH_ACCESS_KEY is not set; it is needed to fetch the pinned photos")
    # a failed pinned fetch must never be replaced by a search result here
    return UnsplashProvider(key, httpx.Client(timeout=10), fallback_to_search=False)


def _run(
    argv: list[str] | None,
    engine_factory: Callable[[], Engine] | None,
    photo_provider_factory: Callable[[], PhotoProvider] | None,
) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.seed.apply_photos", description=__doc__.split("\n\n")[0]
    )
    parser.add_argument("--dry-run", action="store_true", help="no Unsplash request, no write")
    args = parser.parse_args(argv)

    if not photos_module.PINNED_PHOTOS:
        print("no pinned photos configured")
        return 0
    try:
        engine = (engine_factory or make_engine)()
    except RuntimeError as exc:  # DATABASE_URL unset; message names no secret
        raise CliError(str(exc)) from exc
    try:
        _preflight(engine)
        if args.dry_run:
            with Session(engine) as session:  # read-only: counts only
                counts = count_dishes(session)
            print("dry run: nothing requested, nothing written; would update")
            for dish_type, n in counts.items():
                print(f"  {dish_type.value}: {n} dishes")
            return 0
        provider = (photo_provider_factory or default_photo_provider)()
        try:
            with session_scope(engine) as session:
                report = apply_pinned_photos(session, provider)
        except DBAPIError as exc:  # rolled back by session_scope; no SQL or parameters shown
            raise CliError(
                f"database error while applying photos ({type(exc).__name__}); nothing was changed"
            ) from exc
        finally:
            close = getattr(provider, "close", None)
            if close is not None:
                close()
    finally:
        engine.dispose()
    for dish_type, n in report.updated.items():
        print(f"{dish_type.value}: pinned photo applied ({n} dishes)")
    for dish_type in report.skipped:
        print(f"{dish_type.value}: pinned photo could not be fetched; nothing changed")
    for dish_type in report.refused:
        print(f"{dish_type.value}: rate limited / key rejected; nothing changed")
    return 2 if report.skipped or report.refused else 0


def main(
    argv: list[str] | None = None,
    *,
    engine_factory: Callable[[], Engine] | None = None,
    photo_provider_factory: Callable[[], PhotoProvider] | None = None,
) -> int:
    try:
        return _run(argv, engine_factory, photo_provider_factory)
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
