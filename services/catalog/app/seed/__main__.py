"""CLI: ``python -m app.seed [--source PATH] [--limit-per-cuisine N] [--dry-run]``.

Downloads the MenuVision parquet to ``data/raw/menuvision.parquet`` when missing, enriches and
embeds a stratified sample, and replaces the catalog rows in one transaction. ``--dry-run``
uses the rule enricher and fake embeddings, touches no database and calls no AWS service.
"""

import argparse
import hashlib
import os
import sys
from collections.abc import Callable
from pathlib import Path

import httpx
from dish_common.db import make_engine, session_scope
from dish_embeddings import EmbeddingError, EmbeddingProvider, FakeEmbeddingProvider
from sqlalchemy import Engine, select
from sqlalchemy.exc import OperationalError, ProgrammingError

from app.models import Dish, DishTag, Restaurant
from app.seed.enrich import Enricher, RuleEnricher
from app.seed.ingredients import DEFAULT_SOURCE
from app.seed.photos import NullPhotoProvider, PhotoProvider, UnsplashProvider
from app.seed.pipeline import build_catalog, load_catalog, summarize
from app.seed.rows import load_raw, sample

DATASET_REVISION = "19092ed5256cd0267691e6ce964c4c899271cedb"
DATASET_SHA256 = "7bb41b82956a5f8cd5b69eb0e1d16fd62df2c8251d09f85dd27b38262fc35654"
DATASET_URL = (
    "https://huggingface.co/datasets/erezmelzer/MenuVision/resolve/"
    f"{DATASET_REVISION}/data/train-00000-of-00001.parquet"
)


class CliError(Exception):
    """A user-facing failure: printed as one line, exit code 2."""


def _mismatch(actual: str) -> CliError:
    return CliError(
        f"dataset checksum mismatch (expected {DATASET_SHA256[:12]}, got {actual[:12]})"
    )


def verify_dataset(path: Path) -> None:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            digest.update(chunk)
    actual = digest.hexdigest()
    if actual != DATASET_SHA256:
        raise CliError(
            f"{path} does not match the pinned dataset (expected {DATASET_SHA256[:12]}, "
            f"got {actual[:12]}); delete the file to re-download, or pass --source PATH"
        )


def download_dataset(dest: Path, client: httpx.Client | None = None) -> None:
    if dest.exists():
        return
    own = client is None
    client = client or httpx.Client(follow_redirects=True, timeout=120)
    tmp = dest.with_name(dest.name + ".part")
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        print(f"downloading dataset to {dest}")
        digest = hashlib.sha256()
        with client.stream("GET", DATASET_URL) as response:
            response.raise_for_status()
            with tmp.open("wb") as fh:
                for chunk in response.iter_bytes():
                    digest.update(chunk)
                    fh.write(chunk)
        if digest.hexdigest() != DATASET_SHA256:
            raise _mismatch(digest.hexdigest())
        tmp.replace(dest)
    except httpx.HTTPError as exc:
        raise CliError(
            f"dataset download failed ({type(exc).__name__}); pass --source PATH to a local file"
        ) from exc
    except OSError as exc:
        raise CliError(f"dataset download failed ({type(exc).__name__}: {exc.strerror})") from exc
    finally:
        tmp.unlink(missing_ok=True)  # no-op after a successful rename
        if own:
            client.close()


def _aws_session():
    import boto3

    session = boto3.Session(region_name=os.environ.get("AWS_REGION") or None)
    if session.get_credentials() is None:
        raise CliError("AWS credentials not found; configure them (or use --dry-run)")
    if not session.region_name:
        raise CliError(
            "AWS region not set; set AWS_REGION (or AWS_DEFAULT_REGION), or use --dry-run"
        )
    return session


def default_embedder() -> EmbeddingProvider:
    from dish_embeddings.bedrock_provider import BedrockEmbeddingProvider

    session = _aws_session()
    return BedrockEmbeddingProvider(region_name=session.region_name)


def default_enricher() -> Enricher:
    model_id = os.environ.get("BEDROCK_LLM_MODEL_ID")
    if not model_id:
        print("note: BEDROCK_LLM_MODEL_ID is not set; using rule-based enrichment")
        return RuleEnricher()
    from botocore.config import Config

    from app.seed.llm_enrich import BedrockEnricher

    client = _aws_session().client(
        "bedrock-runtime", config=Config(retries={"mode": "adaptive", "max_attempts": 5})
    )
    return BedrockEnricher(client, model_id, fallback=RuleEnricher())


def default_photo_provider(dry_run: bool) -> PhotoProvider:
    key = os.environ.get("UNSPLASH_ACCESS_KEY")
    if not key or dry_run:
        return NullPhotoProvider()
    return UnsplashProvider(key, httpx.Client(timeout=10))


def _preflight(engine: Engine) -> None:
    """Fail before any billed call when the database is down or the schema is not migrated."""
    try:
        with engine.connect() as conn:
            for model in (Restaurant, Dish, DishTag):
                conn.execute(select(model).limit(0))
    except (OperationalError, ProgrammingError) as exc:
        raise CliError(
            "cannot use the catalog schema; check DATABASE_URL and run `alembic upgrade head`"
        ) from exc


def _check_enrichment(enricher: Enricher, n_dishes: int) -> None:
    """Abort when a configured LLM enricher failed for every dish (model/access/region error)."""
    first_error = getattr(enricher, "first_error", None)
    if first_error and n_dishes and getattr(enricher, "fallback_count", 0) == n_dishes:
        raise CliError(
            f"Claude enrichment failed for every dish ({first_error}); "
            "fix BEDROCK_LLM_MODEL_ID, region or access, or unset it for rule-based enrichment"
        )


def _run(
    argv: list[str] | None,
    embedder_factory: Callable[[], EmbeddingProvider] | None,
    enricher_factory: Callable[[], Enricher] | None,
    engine_factory: Callable[[], Engine] | None,
    http_client: httpx.Client | None,
    photo_provider_factory: Callable[[], PhotoProvider] | None = None,
) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m app.seed", description=__doc__.split("\n\n")[0]
    )
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--limit-per-cuisine", type=int, default=50)
    parser.add_argument("--dry-run", action="store_true", help="no database, no AWS")
    args = parser.parse_args(argv)

    if args.source.exists():
        if args.source == DEFAULT_SOURCE:  # an explicit --source file is trusted
            verify_dataset(args.source)
    else:
        download_dataset(args.source, http_client)
    if args.dry_run:
        engine = None
        embedder: EmbeddingProvider = FakeEmbeddingProvider()
        enricher: Enricher = RuleEnricher()
    else:
        try:
            engine = (engine_factory or make_engine)()
        except RuntimeError as exc:  # DATABASE_URL unset; message names no secret
            raise CliError(str(exc)) from exc
        _preflight(engine)
        embedder = (embedder_factory or default_embedder)()
        enricher = (enricher_factory or default_enricher)()

    rows = sample(load_raw(args.source), per_cuisine=args.limit_per_cuisine)
    photos = (
        photo_provider_factory()
        if photo_provider_factory and not args.dry_run
        else default_photo_provider(args.dry_run)
    )
    try:
        data = build_catalog(
            rows,
            enricher,
            embedder,
            photos,
            after_enrichment=lambda: _check_enrichment(enricher, len(rows)),
        )
    finally:
        close = getattr(photos, "close", None)
        if close is not None:
            close()  # the default provider owns its httpx.Client
    if engine is not None:
        with session_scope(engine) as session:
            report = load_catalog(session, data)
        print(
            f"loaded {report.restaurants} restaurants, {report.dishes} dishes, "
            f"{report.tags} tags (replaced {report.deleted_restaurants} restaurants, "
            f"{report.deleted_dishes} dishes, {report.deleted_tags} tags)"
        )
    else:
        print("dry run: nothing written")
    print(summarize(data))


def main(
    argv: list[str] | None = None,
    *,
    embedder_factory: Callable[[], EmbeddingProvider] | None = None,
    enricher_factory: Callable[[], Enricher] | None = None,
    engine_factory: Callable[[], Engine] | None = None,
    http_client: httpx.Client | None = None,
    photo_provider_factory: Callable[[], PhotoProvider] | None = None,
) -> int:
    try:
        _run(
            argv,
            embedder_factory,
            enricher_factory,
            engine_factory,
            http_client,
            photo_provider_factory,
        )
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except EmbeddingError as exc:
        print(f"error: embedding failed, database unchanged ({exc})", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
