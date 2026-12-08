import os

# A user's .env must never make the suite send traces (langsmith is installed via langgraph).
for _name in (
    "LANGSMITH_TRACING",
    "LANGSMITH_TRACING_V2",
    "LANGCHAIN_TRACING",
    "LANGCHAIN_TRACING_V2",
):
    os.environ[_name] = "false"

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import pytest
from dish_common import NotFoundError, UnavailableError
from dish_common.db import make_engine
from dish_common.testing import (
    describe_fingerprint_diff,
    schema_fingerprint,
    temp_schema_engine,
)
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.agent.llm import LlmResult, ToolSpec
from app.clients import CanonicalDish, HardPref, Preferable, ProfileData
from app.deps import (
    get_agent_runner,
    get_catalog_client,
    get_db,
    get_index_provider,
    get_profile_client,
)
from app.main import app
from app.models import Base
from app.provider import IndexProvider
from app.tracing import NoopTracer, Tracer, set_tracer
from tests.helpers import make_snapshot

if TYPE_CHECKING:
    from app.agent.graph import AgentRunner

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
class LlmCall:
    tool: str
    system: str
    user: str


class FakeLlm:
    """Scripted LlmClient. Each call takes the next queued output: a dict (returned as the tool
    input), an exception (raised), or a callable (called with the LlmCall; its return is used
    the same way). An unscripted call raises AssertionError (the graph treats it as a failure,
    so tests also assert on `calls`)."""

    def __init__(self, *outputs: object, model_id: str = "fake-model") -> None:
        self.model_id = model_id
        self.outputs: list[object] = list(outputs)
        self.calls: list[LlmCall] = []

    def call(self, system: str, user: str, tool: ToolSpec) -> LlmResult:
        call = LlmCall(tool.name, system, user)
        self.calls.append(call)
        if not self.outputs:
            raise AssertionError("unscripted LLM call")
        out = self.outputs.pop(0)
        if callable(out) and not isinstance(out, type):
            out = out(call)
        if isinstance(out, BaseException) or (
            isinstance(out, type) and issubclass(out, BaseException)
        ):
            raise out
        return LlmResult(data=out, input_tokens=11, output_tokens=7, latency_s=0.01)  # type: ignore[arg-type]


class FakeEmbedder:
    """EmbeddingProvider stand-in. `vector` may be an exception to raise from embed_query."""

    def __init__(
        self,
        model_id: str = "test-model",
        dimensions: int = 2,
        vector: object = (0.0, 1.0),
    ) -> None:
        self.model_id = model_id
        self.dimensions = dimensions
        self.vector = vector
        self.calls: list[str] = []

    def embed_query(self, text: str) -> list[float]:
        self.calls.append(text)
        if isinstance(self.vector, BaseException):
            raise self.vector
        return [float(x) for x in self.vector]  # type: ignore[union-attr]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(t) for t in texts]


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
    hard_pref_calls: list[tuple[str, str, str]] = field(default_factory=list)
    orders: list[dict] = field(default_factory=list)
    profile_write_down: bool = False
    nudge_calls: list[list[tuple[str, float]]] = field(default_factory=list)
    llm: FakeLlm | None = None
    embedder: FakeEmbedder | None = None


class _FakeProfileClient:
    def __init__(self, fakes: Fakes) -> None:
        self._fakes = fakes

    def profile(self) -> ProfileData:
        if self._fakes.profile_down:
            raise UnavailableError("profile is unavailable")
        return self._fakes.profile

    def add_hard_pref(self, type: str, value: str, source: str = "feedback") -> None:
        f = self._fakes
        if f.profile_write_down:
            raise UnavailableError("profile is unavailable")
        f.hard_pref_calls.append((type, value, source))
        if not any(h.type == type and h.value == value for h in f.profile.hard_prefs):
            f.profile.hard_prefs.append(HardPref(type=type, value=value))

    def nudge(self, nudges: list[tuple[str, float]]) -> None:
        f = self._fakes
        if f.profile_write_down:
            raise UnavailableError("profile is unavailable")
        f.nudge_calls.append(list(nudges))

    def create_order(self, dish_id: int, restaurant_id: int, tags: list[str]) -> int:
        f = self._fakes
        if f.profile_write_down:
            raise UnavailableError("profile is unavailable")
        f.orders.append({"dish_id": dish_id, "restaurant_id": restaurant_id, "tags": tags})
        keys = [("tag", t) for t in dict.fromkeys(tags)] + [("restaurant", str(restaurant_id))]
        for type_, value in keys:
            for p in f.profile.preferables:
                if (p.type, p.value) == (type_, value):
                    p.weight = max(p.weight, min(2.0, p.weight + 0.25))
                    break
            else:
                f.profile.preferables.append(Preferable(type=type_, value=value, weight=0.25))
        return len(f.orders)


class _FakeCatalogClient:
    def __init__(self, fakes: Fakes) -> None:
        self._fakes = fakes

    def snapshot(self) -> dict:
        self._fakes.snapshot_calls += 1
        if self._fakes.catalog_down:
            raise UnavailableError("catalog is unavailable")
        return self._fakes.snapshot

    def dish(self, dish_id: int) -> CanonicalDish:
        if self._fakes.catalog_down:
            raise UnavailableError("catalog is unavailable")
        for d in self._fakes.snapshot["dishes"]:
            if d["id"] == dish_id:
                return CanonicalDish(
                    id=d["id"], restaurant_id=d["restaurant_id"], tags=d.get("tags", {})
                )
        raise NotFoundError("dish not found")


def make_provider(fakes: Fakes) -> IndexProvider:
    return IndexProvider(_FakeCatalogClient(fakes), ttl=10_000.0, max_stale=20_000.0)  # type: ignore[arg-type]


def make_runner(
    fakes: Fakes, provider: IndexProvider | None = None, tracer: Tracer | None = None
) -> "AgentRunner":
    from app.agent.graph import AgentDeps, AgentRunner

    deps = AgentDeps(
        provider=provider if provider is not None else make_provider(fakes),
        profile_client=_FakeProfileClient(fakes),  # type: ignore[arg-type]
        llm=fakes.llm,
        embedder=fakes.embedder,
        tracer=tracer if tracer is not None else NoopTracer(),
    )
    return AgentRunner(deps)


# Eight dishes at eight restaurants. With no want vector and no taste every score is 0, so the
# score order is the dish-id order.
GRAPH_DISHES = [
    dish(1, 1, [1.0, 0.0], name="Margherita", restaurant_name="Luigi's",
         tags={"cuisine": ["italian"], "weight": ["heavy"], "ingredient": ["garlic"]}),
    dish(2, 2, [0.9, 0.1], name="Pad Thai", restaurant_name="Bangkok House",
         tags={"cuisine": ["thai"], "weight": ["light"], "ingredient": ["peanut"]}),
    dish(3, 3, [0.0, 1.0], name="Caesar Salad", restaurant_name="Green Bar",
         tags={"cuisine": ["american"], "dish_type": ["salad"], "weight": ["light"]}),
    dish(4, 4, [0.1, 0.9], name="Ramen", restaurant_name="Noodle Den",
         tags={"cuisine": ["chinese"], "dish_type": ["soup"], "weight": ["heavy"],
               "ingredient": ["garlic"]}),
    dish(5, 5, [0.5, 0.5], name="Tofu Curry", restaurant_name="Spice Route",
         tags={"cuisine": ["indian"], "diet": ["vegan"], "weight": ["light"],
               "ingredient": ["tofu"]}),
    dish(6, 6, [0.7, 0.3], name="Smash Burger", restaurant_name="Grill",
         tags={"cuisine": ["american"], "dish_type": ["burger"], "weight": ["heavy"]}),
    dish(7, 7, [0.3, 0.7], name="Pho", restaurant_name="Saigon",
         tags={"cuisine": ["thai"], "dish_type": ["soup"], "weight": ["light"],
               "ingredient": ["cilantro"]}),
    dish(8, 8, [0.6, 0.4], name="Lasagna", restaurant_name="Nonna",
         tags={"cuisine": ["italian"], "dish_type": ["pasta"], "weight": ["heavy"],
               "ingredient": ["mushroom"]}),
]  # fmt: skip

GRAPH_TAGS = tuple(
    sorted({f"{g}:{v}" for d in GRAPH_DISHES for g, vs in d["tags"].items() for v in vs})
)


def graph_fakes(**kw) -> Fakes:
    return Fakes(snapshot=make_snapshot(GRAPH_DISHES), **kw)


def session_state(**kw):
    from app.agent.state import SessionState

    values = {
        "required": frozenset(),
        "excluded": frozenset(),
        "preferred": frozenset(),
        "want_vec": None,
        "shown": (),
        "tag_weights": {},
        "asked_tags": (),
        "agent_questions": 0,
        "pending_question": None,
        "intent_text": None,
    }
    values.update(kw)
    return SessionState(**values)


def recommend(*picks: tuple[int, str] | int) -> dict:
    out = []
    for p in picks:
        dish_id, reason = p if isinstance(p, tuple) else (p, f"reason {p}")
        out.append({"id": dish_id, "reason": reason})
    return {"action": "recommend", "picks": out}


def intent(required=(), excluded=(), preferred=()) -> dict:
    return {
        "required_tags": list(required),
        "excluded_tags": list(excluded),
        "preferred_tags": list(preferred),
    }


@dataclass
class RecordedGeneration:
    name: str
    model: str
    prompt_version: str
    input: object
    output: object = None
    usage: object = None

    def set_output(self, output: object, usage=None) -> None:
        self.output = output
        self.usage = usage


class RecordingTracer:
    def __init__(self) -> None:
        self.spans: list[str] = []
        self.generations: list[RecordedGeneration] = []

    @contextmanager
    def span(self, name: str, **attrs: object) -> Iterator[None]:
        self.spans.append(name)
        yield

    @contextmanager
    def generation(
        self, name: str, *, model: str, prompt_version: str, input: object
    ) -> Iterator[RecordedGeneration]:
        gen = RecordedGeneration(name, model, prompt_version, input)
        self.generations.append(gen)
        yield gen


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
    # Built per request so a test can set fakes.llm / fakes.embedder after the fixture.
    app.dependency_overrides[get_catalog_client] = lambda: _FakeCatalogClient(fakes)
    app.dependency_overrides[get_agent_runner] = lambda: make_runner(fakes, provider)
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
