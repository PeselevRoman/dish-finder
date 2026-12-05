"""Property test: the constraint guarantee holds against any picker."""

import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain import Candidate, Context, Exclusions, LongTerm, SessionTags
from app.index import CatalogIndex
from app.search import SHORTLIST_SIZE, search
from app.suggest import pick_suggestions
from app.validate import validate_picks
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


def _tagset(dish: dict) -> set[str]:
    return {f"{g}:{v}" for g, vs in dish["tags"].items() for v in vs}


@st.composite
def scenarios(draw, min_dishes=1, max_ban=4):
    n_rest = draw(st.integers(1, 8))
    n_dish = draw(st.integers(min_dishes, 40))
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
                "tags": _group_tags(
                    draw(st.lists(st.sampled_from(TAG_POOL), unique=True, max_size=4))
                ),
                "embedding": vec.tolist(),
            }
        )
    dish_ids = [d["id"] for d in dishes]
    all_ids = dish_ids + [1000, 1001]  # two ids that do not exist
    rest_ids = list(range(1, n_rest + 1)) + [99]
    dish_tag_sets = {d["id"]: _tagset(d) for d in dishes}
    exclusions = Exclusions(
        banned_restaurants=draw(st.frozensets(st.sampled_from(rest_ids), max_size=2)),
        banned_dishes=draw(st.frozensets(st.sampled_from(all_ids), max_size=max_ban)),
        hated_ingredients=draw(st.frozensets(st.sampled_from(INGREDIENT_NAMES), max_size=1)),
    )
    # required tags come from a real dish so that eligible dishes occur often
    anchor = draw(st.sampled_from(dishes))
    required = draw(
        st.frozensets(st.sampled_from(sorted(dish_tag_sets[anchor["id"]]) or TAG_POOL), max_size=2)
    )
    session = SessionTags(
        required=required,
        excluded=draw(st.frozensets(st.sampled_from(TAG_POOL), max_size=2)),
        preferred=draw(st.frozensets(st.sampled_from(TAG_POOL), max_size=3)),
    )
    shown = draw(st.frozensets(st.sampled_from(all_ids), max_size=max_ban))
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
    # hostile picker: one id from every non-empty violation class, plus noise and repeats
    hated = {f"ingredient:{i}" for i in exclusions.hated_ingredients}
    violating = [
        sorted(exclusions.banned_dishes),
        sorted(shown),
        [d["id"] for d in dishes if d["restaurant_id"] in exclusions.banned_restaurants],
        [i for i, t in dish_tag_sets.items() if not required <= t],
        [i for i, t in dish_tag_sets.items() if session.excluded & t],
        [i for i, t in dish_tag_sets.items() if hated & t],
    ]
    hostile = [draw(st.sampled_from(group)) for group in violating if group]
    hostile += draw(st.lists(st.sampled_from(all_ids + [5000, -1, 0]), max_size=8))
    hostile += draw(st.lists(st.sampled_from(hostile), max_size=4)) if hostile else []
    hostile = draw(st.permutations(hostile))
    count = draw(st.integers(1, 5))
    return dishes, ctx, hostile, count


@settings(max_examples=200, deadline=None)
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
    ex, session_tags = ctx.exclusions, ctx.session_tags

    for c in result:  # (a) exclusions, (b) session tags
        assert c.restaurant_id not in ex.banned_restaurants
        assert c.dish_id not in ex.banned_dishes
        tags = dish_tags(c.dish_id)
        assert not {f"ingredient:{i}" for i in ex.hated_ingredients} & tags
        assert session_tags.required <= tags
        assert not session_tags.excluded & tags
    assert not set(ids) & ctx.shown  # (c)
    assert len(ids) == len(set(ids))  # (d)
    assert len(ids) <= count  # (e)
    shortlist = {c.dish_id for c in search(index, ctx, SHORTLIST_SIZE)}  # (f)
    assert set(ids) <= shortlist

    def eligible(d) -> bool:  # (g)
        tags = dish_tags(d["id"])
        return (
            d["restaurant_id"] not in ex.banned_restaurants
            and d["id"] not in ex.banned_dishes
            and not {f"ingredient:{i}" for i in ex.hated_ingredients} & tags
            and session_tags.required <= tags
            and not session_tags.excluded & tags
            and d["id"] not in ctx.shown
        )

    # liveness and variety, computed from the raw dishes
    eligible_dishes = [d for d in dishes if eligible(d)]
    eligible_restaurants = {d["restaurant_id"] for d in eligible_dishes}
    _assert_size_and_variety(result, count, len(eligible_dishes), len(eligible_restaurants))


def _assert_size_and_variety(result, count, n_eligible_dishes, n_eligible_restaurants, cap=None):
    cap = SHORTLIST_SIZE if cap is None else cap
    assert len(result) == min(count, n_eligible_dishes, cap)
    rests = {c.restaurant_id for c in result}
    assert len(rests) == min(len(result), n_eligible_restaurants)
    if n_eligible_restaurants >= count:
        assert len(rests) == len(result)


@settings(max_examples=200, deadline=None)
@given(scenarios(min_dishes=1, max_ban=4))
def test_validator_rechecks_exclusions_on_a_hostile_shortlist(scenario):
    """validate_picks must not trust its shortlist: feed it the whole catalog."""
    dishes, ctx, hostile, count = scenario
    index = CatalogIndex.from_snapshot(make_snapshot(dishes))
    by_id = {d["id"]: d for d in dishes}
    shortlist = [Candidate(d["id"], d["restaurant_id"], 1.0) for d in dishes]
    picks = list(hostile) + [d["id"] for d in dishes]
    result = validate_picks(index, ctx, shortlist, picks, count)
    ex, session_tags = ctx.exclusions, ctx.session_tags
    hated = {f"ingredient:{i}" for i in ex.hated_ingredients}
    for c in result:
        tags = _tagset(by_id[c.dish_id])
        assert c.restaurant_id not in ex.banned_restaurants
        assert c.dish_id not in ex.banned_dishes
        assert not hated & tags
        assert session_tags.required <= tags
        assert not session_tags.excluded & tags
    ids = [c.dish_id for c in result]
    assert not set(ids) & ctx.shown
    assert len(ids) == len(set(ids)) <= count
    eligible_dishes = [d for d in dishes if _eligible_raw(d, ctx)]
    # the shortlist here is the whole catalog, so only count and eligibility cap the result
    _assert_size_and_variety(
        result,
        count,
        len(eligible_dishes),
        len({d["restaurant_id"] for d in eligible_dishes}),
        cap=len(dishes),
    )


def _eligible_raw(d: dict, ctx: Context) -> bool:
    """Independent oracle on the raw dish dict; never goes through search or filter_mask."""
    hated = {f"ingredient:{i}" for i in ctx.exclusions.hated_ingredients}
    t = _tagset(d)
    return (
        d["restaurant_id"] not in ctx.exclusions.banned_restaurants
        and d["id"] not in ctx.exclusions.banned_dishes
        and d["id"] not in ctx.shown
        and not hated & t
        and ctx.session_tags.required <= t
        and not ctx.session_tags.excluded & t
    )


def _reference_eligible(dishes: list[dict], ctx: Context) -> list[int]:
    """Used only by the generator coverage test."""
    return [d["id"] for d in dishes if _eligible_raw(d, ctx)]


def test_strategies_produce_eligible_dishes_and_hostile_ids():
    """Generator coverage.

    Hypothesis draws literals harvested from imported project modules, so derandomized tests
    can change when imports change.
    """
    seen = {"total": 0, "eligible": 0}

    @settings(max_examples=100, deadline=None, derandomize=True, database=None)
    @given(scenarios(min_dishes=8, max_ban=3))
    def check(scenario):
        dishes, ctx, hostile, _count = scenario
        seen["total"] += 1
        seen["eligible"] += bool(_reference_eligible(dishes, ctx))
        ex, sess = ctx.exclusions, ctx.session_tags
        hated = {f"ingredient:{i}" for i in ex.hated_ingredients}
        hostile_set = set(hostile)
        if ex.banned_dishes:
            assert hostile_set & ex.banned_dishes
        if ctx.shown:
            assert hostile_set & ctx.shown
        banned_rest = {d["id"] for d in dishes if d["restaurant_id"] in ex.banned_restaurants}
        if banned_rest:
            assert hostile_set & banned_rest
        missing_required = {d["id"] for d in dishes if not sess.required <= _tagset(d)}
        if missing_required:
            assert hostile_set & missing_required
        with_excluded = {d["id"] for d in dishes if sess.excluded & _tagset(d)}
        if with_excluded:
            assert hostile_set & with_excluded
        with_hated = {d["id"] for d in dishes if hated & _tagset(d)}
        if with_hated:
            assert hostile_set & with_hated

    check()
    assert seen["total"] > 0
    assert seen["eligible"] / seen["total"] > 0.6
