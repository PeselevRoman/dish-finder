import os
from collections.abc import Iterator
from dataclasses import dataclass, field

import pytest
from dish_common import UnavailableError
from dish_common.db import make_engine
from dish_common.testing import (
    describe_fingerprint_diff,
    schema_fingerprint,
    temp_schema_engine,
)
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.clients import ProfileData
from app.deps import get_db, get_index_provider, get_profile_client
from app.main import app
from app.models import Base
from app.provider import IndexProvider
from app.tracing import NoopTracer, set_tracer
from tests.helpers import make_snapshot

REAL_SCHEMAS = ("catalog", "profile", "recommender")


def pytest_configure(config: pytest.Config) -> None:
    if not os.environ.get("DATABASE_URL"):
        raise pytest.UsageError(
            "DATABASE_URL is not set. Run tests with: uv run --env-file ../../.env pytest"
        )


@pytest.fixture
def temp_engine() -> Iterator[Engine]:
    with temp_schema_engine("recommender", Base.metadata) as engine:
        yield engine


@pytest.fixture(scope="session", autouse=True)
def real_schemas_unchanged() -> Iterator[None]:
    """Read-only guard: the tests must leave the real schemas untouched."""
    engine = make_engine()
    try:
        before = schema_fingerprint(engine, REAL_SCHEMAS)
        yield
        diff = describe_fingerprint_diff(before, schema_fingerprint(engine, REAL_SCHEMAS))
    finally:
        engine.dispose()
    if diff:
        pytest.fail(f"the test run changed the real schemas:\n{diff}", pytrace=False)


def dish(i: int, restaurant: int, embedding: list[float], **kw) -> dict:
    return {"id": i, "restaurant_id": restaurant, "embedding": embedding, **kw}


DEFAULT_DISHES = [
    dish(1, 1, [1.0, 0.0], tags={"cuisine": ["italian"]}),
    dish(2, 2, [0.9, 0.1], tags={"cuisine": ["thai"]}),
    dish(3, 3, [0.0, 1.0], tags={"cuisine": ["italian"]}),
    dish(4, 4, [0.1, 0.9], tags={"cuisine": ["thai"]}),
    dish(5, 5, [0.5, 0.5], tags={"cuisine": ["italian"]}),
]


@dataclass
class Fakes:
    """Mutable stand-ins for Profile and Catalog; tests edit them between calls."""

    profile: ProfileData = field(
        default_factory=lambda: ProfileData(favorites=[], hard_prefs=[], preferables=[])
    )
    snapshot: dict = field(default_factory=lambda: make_snapshot(DEFAULT_DISHES))
    profile_down: bool = False
    catalog_down: bool = False
    snapshot_calls: int = 0


class _FakeProfileClient:
    def __init__(self, fakes: Fakes) -> None:
        self._fakes = fakes

    def profile(self) -> ProfileData:
        if self._fakes.profile_down:
            raise UnavailableError("profile is unavailable")
        return self._fakes.profile


class _FakeCatalogClient:
    def __init__(self, fakes: Fakes) -> None:
        self._fakes = fakes

    def snapshot(self) -> dict:
        self._fakes.snapshot_calls += 1
        if self._fakes.catalog_down:
            raise UnavailableError("catalog is unavailable")
        return self._fakes.snapshot


@dataclass
class Api:
    client: TestClient
    fakes: Fakes
    engine: Engine


@pytest.fixture
def api(temp_engine: Engine) -> Iterator[Api]:
    fakes = Fakes()
    provider = IndexProvider(_FakeCatalogClient(fakes), ttl=10_000.0, max_stale=20_000.0)  # type: ignore[arg-type]

    def _db() -> Iterator[Session]:
        with Session(temp_engine) as session:
            yield session

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_index_provider] = lambda: provider
    app.dependency_overrides[get_profile_client] = lambda: _FakeProfileClient(fakes)
    try:
        with TestClient(app) as client:
            yield Api(client, fakes, temp_engine)
    finally:
        app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _isolated_tracer() -> Iterator[None]:
    set_tracer(NoopTracer())
    yield
    set_tracer(None)
