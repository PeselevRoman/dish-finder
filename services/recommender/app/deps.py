from collections.abc import Iterator
from functools import lru_cache

from dish_common.db import make_engine
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.clients import CatalogClient, ProfileClient
from app.provider import IndexProvider
from app.settings import get_settings


@lru_cache(maxsize=1)
def _engine() -> Engine:
    return make_engine()


def get_db() -> Iterator[Session]:
    with Session(_engine()) as session:
        yield session


@lru_cache(maxsize=1)
def get_index_provider() -> IndexProvider:
    s = get_settings()
    return IndexProvider(
        CatalogClient(s.catalog_url, s.snapshot_timeout),
        s.index_ttl_seconds,
        s.index_max_stale_seconds,
    )


@lru_cache(maxsize=1)
def get_profile_client() -> ProfileClient:
    s = get_settings()
    return ProfileClient(s.profile_url, s.http_timeout)
