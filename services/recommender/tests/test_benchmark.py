"""NFR6: shortlist retrieval over a 10,000-dish catalog stays under 100 ms (median).

Skipped by default (--benchmark-skip). Run with:
    uv run --env-file ../../.env pytest -o addopts="" tests/test_benchmark.py --benchmark-only -q
"""

import numpy as np
import pytest
from dish_common.vocabulary import GROUP_ENUMS

from app.domain import Context, Exclusions, LongTerm, SessionTags
from app.index import CatalogIndex
from app.search import filter_mask, search
from app.tags import tag
from tests.helpers import make_snapshot

N_DISHES = 10_000
N_RESTAURANTS = 100
DIMS = 1024
TAGS_PER_DISH = 8
LIMIT_SECONDS = 0.1


def _vocabulary_tags() -> tuple[list[str], list[str]]:
    all_tags = sorted(tag(g.value, m.value) for g, e in GROUP_ENUMS.items() for m in e)
    ingredients = [t for t in all_tags if t.startswith("ingredient:")]
    return all_tags, ingredients


@pytest.fixture(scope="module")
def scenario() -> tuple[CatalogIndex, Context]:
    rng = np.random.default_rng(42)
    all_tags, ingredients = _vocabulary_tags()
    others = [t for t in all_tags if t not in ingredients[:2]]
    pool = ingredients[:2] + [others[i] for i in rng.choice(len(others), 58, replace=False)]

    embeddings = rng.standard_normal((N_DISHES, DIMS)).astype(np.float32)
    picks = np.argsort(rng.random((N_DISHES, len(pool))), axis=1)[:, :TAGS_PER_DISH]
    restaurants = rng.integers(1, N_RESTAURANTS + 1, N_DISHES)
    dishes = []
    for i in range(N_DISHES):
        grouped: dict[str, list[str]] = {}
        for p in picks[i]:
            g, v = pool[p].split(":", 1)
            grouped.setdefault(g, []).append(v)
        dishes.append(
            {
                "id": i + 1,
                "restaurant_id": int(restaurants[i]),
                "tags": grouped,
                "embedding": embeddings[i].tolist(),
            }
        )
    index = CatalogIndex.from_snapshot(make_snapshot(dishes))

    non_ing = [t for t in pool if not t.startswith("ingredient:")]
    want = rng.standard_normal(DIMS)
    want /= np.linalg.norm(want)
    ctx = Context(
        exclusions=Exclusions(
            banned_restaurants=frozenset({1, 2, 3}),
            banned_dishes=frozenset(int(x) for x in rng.choice(N_DISHES, 30, replace=False) + 1),
            hated_ingredients=frozenset(t.split(":", 1)[1] for t in pool[:2]),
        ),
        session_tags=SessionTags(
            required=frozenset(non_ing[:1]),
            excluded=frozenset(non_ing[1:3]),
            preferred=frozenset(non_ing[3:6]),
        ),
        long_term=LongTerm(
            tag_weights={t: float(rng.uniform(-1, 2)) for t in pool[:20]},
            restaurant_weights={int(r): float(rng.uniform(-1, 2)) for r in range(10, 20)},
        ),
        want_vec=want,
        shown=frozenset(int(x) for x in rng.choice(N_DISHES, 30, replace=False) + 1),
    )
    return index, ctx


def test_search_on_10k_dishes_under_100ms(benchmark, scenario):
    index, ctx = scenario
    assert index.size == N_DISHES
    eligible = int(filter_mask(index, ctx).sum())
    assert eligible >= 200, f"only {eligible} eligible dishes; benchmark would not score much"

    result = benchmark(search, index, ctx, 10)

    assert len(result) == 10
    assert benchmark.stats.stats.median < LIMIT_SECONDS
