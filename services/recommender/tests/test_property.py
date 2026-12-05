"""Property test: the constraint guarantee holds against any picker."""

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain import Context, Exclusions, LongTerm, SessionTags
from app.index import CatalogIndex
from app.search import search
from app.suggest import pick_suggestions
from tests.helpers import make_snapshot

DIM = 8
TAG_POOL = [
    "cuisine:italian",
    "cuisine:thai",
    "cuisine:japanese",
    "diet:vegan",
    "diet:kosher",
    "spice:hot",
    "spice:mild",
    "flavor:savory",
    "flavor:sweet",
    "price:budget",
    "dish_type:pasta",
    "dish_type:soup",
    "ingredient:garlic",
    "ingredient:onion",
    "ingredient:tomato",
]
INGREDIENT_NAMES = [t.split(":", 1)[1] for t in TAG_POOL if t.startswith("ingredient:")]


def _group_tags(tags: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for t in tags:
        g, v = t.split(":", 1)
        out.setdefault(g, []).append(v)
    return out


@st.composite
def scenarios(draw):
    n_rest = draw(st.integers(1, 8))
    n_dish = draw(st.integers(1, 40))
    dishes = []
    for i in range(n_dish):
        vec = np.array(
            draw(st.lists(st.floats(-1, 1), min_size=DIM, max_size=DIM)), dtype=np.float64
        )
        norm = np.linalg.norm(vec)
        vec = vec / norm if norm > 1e-6 else np.eye(DIM)[0]
        dishes.append(
            {
                "id": i + 1,
                "restaurant_id": draw(st.integers(1, n_rest)),
                "tags": _group_tags(draw(st.lists(st.sampled_from(TAG_POOL), unique=True))),
                "embedding": vec.tolist(),
            }
        )
    dish_ids = [d["id"] for d in dishes] + [1000, 1001]  # two ids that do not exist
    rest_ids = list(range(1, n_rest + 1)) + [99]
    tags = st.frozensets(st.sampled_from(TAG_POOL), max_size=3)
    exclusions = Exclusions(
        banned_restaurants=draw(st.frozensets(st.sampled_from(rest_ids), max_size=3)),
        banned_dishes=draw(st.frozensets(st.sampled_from(dish_ids), max_size=6)),
        hated_ingredients=draw(st.frozensets(st.sampled_from(INGREDIENT_NAMES), max_size=2)),
    )
    session = SessionTags(
        required=draw(st.frozensets(st.sampled_from(TAG_POOL), max_size=2)),
        excluded=draw(tags),
        preferred=draw(tags),
    )
    shown = draw(st.frozensets(st.sampled_from(dish_ids), max_size=6))
    want = draw(st.booleans())
    want_vec = (
        np.array(draw(st.lists(st.floats(-1, 1), min_size=DIM, max_size=DIM))) if want else None
    )
    ctx = Context(
        exclusions=exclusions,
        session_tags=session,
        long_term=LongTerm(tag_weights={}, restaurant_weights={}),
        want_vec=want_vec,
        shown=shown,
    )
    hostile = draw(st.lists(st.sampled_from(dish_ids + [5000, -1, 0]), max_size=15))
    count = draw(st.integers(1, 5))
    return dishes, ctx, hostile, count


@pytest.mark.xfail(strict=True, reason="pipeline lands in task 5", raises=NotImplementedError)
@settings(max_examples=100, deadline=None)
@given(scenarios())
def test_constraint_guarantee(scenario):
    dishes, ctx, hostile, count = scenario
    index = CatalogIndex.from_snapshot(make_snapshot(dishes))
    by_id = {d["id"]: d for d in dishes}

    def dish_tags(dish_id: int) -> set[str]:
        return {f"{g}:{v}" for g, vs in by_id[dish_id]["tags"].items() for v in vs}

    def picker(_candidates):
        return hostile

    result = pick_suggestions(index, ctx, count, picker)
    ids = [c.dish_id for c in result]
    ex, st_ = ctx.exclusions, ctx.session_tags

    for c in result:  # (a) exclusions, (b) session tags
        assert c.restaurant_id not in ex.banned_restaurants
        assert c.dish_id not in ex.banned_dishes
        tags = dish_tags(c.dish_id)
        assert not {f"ingredient:{i}" for i in ex.hated_ingredients} & tags
        assert st_.required <= tags
        assert not st_.excluded & tags
    assert not set(ids) & ctx.shown  # (c)
    assert len(ids) == len(set(ids))  # (d)
    rests = [c.restaurant_id for c in result]
    assert len(rests) == len(set(rests))
    assert len(ids) <= count  # (e)
    shortlist = {c.dish_id for c in search(index, ctx, 10)}  # (f)
    assert set(ids) <= shortlist

    def eligible(d) -> bool:  # (g)
        tags = dish_tags(d["id"])
        return (
            d["restaurant_id"] not in ex.banned_restaurants
            and d["id"] not in ex.banned_dishes
            and not {f"ingredient:{i}" for i in ex.hated_ingredients} & tags
            and st_.required <= tags
            and not st_.excluded & tags
            and d["id"] not in ctx.shown
        )

    if any(eligible(d) for d in dishes):
        assert result
