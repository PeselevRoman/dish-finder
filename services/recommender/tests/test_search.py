import numpy as np
import pytest

from app.domain import Context, Exclusions, LongTerm, SessionTags
from app.index import CatalogIndex
from app.search import (
    SHORTLIST_SIZE,
    W_COSINE,
    W_LONG_TERM,
    W_PREFERRED,
    W_SESSION_TAGS,
    filter_mask,
    score_all,
    search,
)
from tests.helpers import make_snapshot


def _dish(i, rid=1, emb=(1.0, 0.0), tags=None):
    return {"id": i, "restaurant_id": rid, "embedding": list(emb), "tags": tags or {}}


def _index(dishes):
    return CatalogIndex.from_snapshot(make_snapshot(dishes))


def _ctx(
    banned_r=(),
    banned_d=(),
    hated=(),
    required=(),
    excluded=(),
    preferred=(),
    tag_weights=None,
    rest_weights=None,
    want=None,
    shown=(),
    session_weights=None,
):
    return Context(
        Exclusions(frozenset(banned_r), frozenset(banned_d), frozenset(hated)),
        SessionTags(frozenset(required), frozenset(excluded), frozenset(preferred)),
        LongTerm(tag_weights or {}, rest_weights or {}),
        want,
        frozenset(shown),
        session_weights or {},
    )


def _eligible(idx, ctx):
    return idx.dish_ids[filter_mask(idx, ctx)].tolist()


def _base():
    return _index(
        [
            _dish(1, 1, tags={"diet": ["vegan"], "ingredient": ["garlic"]}),
            _dish(2, 2, tags={"diet": ["vegan"], "spice": ["hot"]}),
            _dish(3, 2, tags={"spice": ["hot"]}),
            _dish(4, 3),
        ]
    )


def test_banned_restaurant():
    assert _eligible(_base(), _ctx(banned_r=[2])) == [1, 4]


def test_banned_dish():
    assert _eligible(_base(), _ctx(banned_d=[3])) == [1, 2, 4]


def test_hated_ingredient_via_tag():
    assert _eligible(_base(), _ctx(hated=["garlic"])) == [2, 3, 4]


def test_session_excluded():
    assert _eligible(_base(), _ctx(excluded=["spice:hot"])) == [1, 4]


def test_session_required_is_and():
    assert _eligible(_base(), _ctx(required=["diet:vegan"])) == [1, 2]
    assert _eligible(_base(), _ctx(required=["diet:vegan", "spice:hot"])) == [2]


def test_already_shown():
    assert _eligible(_base(), _ctx(shown=[1, 4])) == [2, 3]


def test_stale_ban_ids_and_unknown_ingredient_are_ignored():
    ctx = _ctx(banned_r=[999], banned_d=[998], hated=["nonexistent"])
    assert _eligible(_base(), ctx) == [1, 2, 3, 4]


def test_required_tag_on_no_dish_leaves_nothing_and_excluded_one_changes_nothing():
    idx = _base()
    assert _eligible(idx, _ctx(required=["diet:kosher"])) == []
    assert search(idx, _ctx(required=["diet:kosher"])) == []
    assert _eligible(idx, _ctx(excluded=["diet:kosher"])) == [1, 2, 3, 4]


def test_cosine_orders_by_want_vector():
    idx = _index(
        [_dish(1, 1, emb=(1.0, 0.0)), _dish(2, 2, emb=(0.0, 1.0)), _dish(3, 3, emb=(1.0, 1.0))]
    )
    res = search(idx, _ctx(want=np.array([0.0, 5.0], dtype=np.float32)))
    assert [c.dish_id for c in res] == [2, 3, 1]
    assert res[0].score == pytest.approx(W_COSINE)
    assert res[0].restaurant_id == 2


def test_zero_or_mismatched_want_vector_does_not_raise():
    idx = _index([_dish(1), _dish(2, emb=(0.0, 1.0))])
    assert score_all(idx, _ctx(want=np.zeros(2, dtype=np.float32))).tolist() == [0.0, 0.0]
    assert score_all(idx, _ctx(want=np.ones(5, dtype=np.float32))).tolist() == [0.0, 0.0]


def test_no_want_vector_scores_by_tags_and_long_term_only():
    idx = _base()
    assert score_all(idx, _ctx()).tolist() == [0.0] * 4
    scores = score_all(idx, _ctx(preferred=["spice:hot"], tag_weights={"diet:vegan": 1.0}))
    assert scores[idx.row_of(3)] == pytest.approx(W_PREFERRED)
    assert scores[idx.row_of(1)] == pytest.approx(W_LONG_TERM * 0.5)
    assert scores[idx.row_of(4)] == 0.0


def test_preferred_fraction_raises_score():
    idx = _base()
    ctx = _ctx(preferred=["diet:vegan", "spice:hot", "diet:nothing"])
    s = score_all(idx, ctx)
    assert s[idx.row_of(2)] == pytest.approx(W_PREFERRED * 2 / 3)
    assert s[idx.row_of(1)] == pytest.approx(W_PREFERRED * 1 / 3)
    assert s[idx.row_of(4)] == 0.0


def test_long_term_weights_raise_score_and_stay_bounded():
    idx = _base()
    low = score_all(idx, _ctx(tag_weights={"diet:vegan": 1.0}))
    high = score_all(idx, _ctx(tag_weights={"diet:vegan": 100.0}, rest_weights={1: 100.0}))
    assert high[idx.row_of(1)] > low[idx.row_of(1)] > low[idx.row_of(4)]
    assert high.max() < W_LONG_TERM
    huge = score_all(idx, _ctx(tag_weights={"diet:vegan": 1e12}))
    assert huge.max() < W_LONG_TERM


def test_negative_long_term_weight_lowers_score():
    idx = _index([_dish(1, 1, tags={"cuisine": ["thai"]}), _dish(2, 2)])
    s = score_all(idx, _ctx(tag_weights={"cuisine:thai": -2.0}))
    assert s[idx.row_of(2)] - s[idx.row_of(1)] == pytest.approx(W_LONG_TERM * 2 / 3, abs=1e-9)


def test_long_term_effect_is_bounded():
    idx = _index([_dish(1, 1, tags={"cuisine": ["thai"]}), _dish(2, 2)])
    base = score_all(idx, _ctx())
    for w in (1e12, -1e12):
        s = score_all(idx, _ctx(tag_weights={"cuisine:thai": w}, rest_weights={1: w}))
        assert np.all(np.abs(s - base) <= W_LONG_TERM)


def test_disliked_cuisine_stays_eligible():
    idx = _index([_dish(i, i, tags={"cuisine": ["thai"]}) for i in (1, 2, 3)])
    ctx = _ctx(tag_weights={"cuisine:thai": -2.0})
    assert filter_mask(idx, ctx).all()
    assert sorted(c.dish_id for c in search(idx, ctx)) == [1, 2, 3]


def test_ties_break_by_dish_id():
    idx = _index([_dish(9, 1), _dish(3, 2), _dish(5, 3)])
    assert [c.dish_id for c in search(idx, _ctx())] == [3, 5, 9]


def test_search_returns_at_most_limit():
    idx = _index([_dish(i, i) for i in range(1, 8)])
    assert len(search(idx, _ctx(), limit=3)) == 3
    assert len(search(idx, _ctx())) == 7
    assert [c.dish_id for c in search(idx, _ctx(shown=range(1, 8)))] == []


def test_shortlist_has_each_restaurant_best_then_is_filled_by_score():
    dishes = [_dish(i, 1, emb=(1.0, 0.01 * i)) for i in range(1, 12)]
    dishes += [_dish(100 + r, r, emb=(0.0, 1.0)) for r in range(2, 7)]
    idx = _index(dishes)
    res = search(idx, _ctx(want=np.array([1.0, 0.0], dtype=np.float32)))
    # dish 1 (restaurant 1) and 102..106 (restaurants 2..6) first, then restaurant 1's next
    # best dishes 2..5 fill the shortlist up to 10; the whole list is in score order.
    assert [c.dish_id for c in res] == [1, 2, 3, 4, 5, 102, 103, 104, 105, 106]
    assert {c.restaurant_id for c in res} == {1, 2, 3, 4, 5, 6}
    assert [c.score for c in res] == sorted((c.score for c in res), reverse=True)


def test_shortlist_is_filled_up_to_the_cap_when_few_restaurants():
    dishes = [_dish(i, 1, emb=(1.0, 0.01 * i)) for i in range(1, 7)]
    dishes += [_dish(10 + i, 2, emb=(1.0, 0.5 + 0.01 * i)) for i in range(1, 7)]
    idx = _index(dishes)
    res = search(idx, _ctx(want=np.array([1.0, 0.0], dtype=np.float32)))
    ids = [c.dish_id for c in res]
    assert len(ids) == SHORTLIST_SIZE == len(set(ids))
    assert 1 in ids and 11 in ids
    assert {c.restaurant_id for c in res} == {1, 2}


def test_shortlist_has_all_eligible_dishes_when_fewer_than_the_cap():
    idx = _index([_dish(i, 1, emb=(1.0, 0.1 * i)) for i in (7, 3, 5)])
    res = search(idx, _ctx(want=np.array([1.0, 0.0], dtype=np.float32)))
    assert [c.dish_id for c in res] == [3, 5, 7]


def test_many_restaurants_give_one_dish_each_up_to_the_cap():
    dishes = [_dish(i, i, emb=(1.0, 0.01 * i)) for i in range(1, 13)]
    dishes += [_dish(100 + i, i, emb=(1.0, 0.5)) for i in range(1, 13)]
    idx = _index(dishes)
    res = search(idx, _ctx(want=np.array([1.0, 0.0], dtype=np.float32)))
    assert [c.dish_id for c in res] == list(range(1, 11))
    assert len({c.restaurant_id for c in res}) == SHORTLIST_SIZE


def test_filler_dishes_are_still_eligible_only():
    dishes = [_dish(i, 1, emb=(1.0, 0.01 * i)) for i in range(1, 6)]
    idx = _index(dishes)
    res = search(idx, _ctx(banned_d=[2], shown=[3]))
    assert [c.dish_id for c in res] == [1, 4, 5]
    assert [c.dish_id for c in search(idx, _ctx(banned_r=[1]))] == []


def test_shortlist_restaurant_ties_break_by_dish_id():
    idx = _index([_dish(9, 1), _dish(3, 1), _dish(5, 2)])
    assert [c.dish_id for c in search(idx, _ctx())] == [3, 5, 9]


def _light_index():
    return _index(
        [
            _dish(1, 1, tags={"weight": ["light"]}),
            _dish(2, 2),
        ]
    )


def test_session_tag_weight_raises_and_lowers_score():
    idx = _light_index()
    up = score_all(idx, _ctx(session_weights={"weight:light": 1.0}))
    assert up[idx.row_of(1)] - up[idx.row_of(2)] == pytest.approx(W_SESSION_TAGS)
    assert [c.dish_id for c in search(idx, _ctx(session_weights={"weight:light": 1.0}))] == [1, 2]
    down = score_all(idx, _ctx(session_weights={"weight:light": -1.0}))
    assert down[idx.row_of(2)] - down[idx.row_of(1)] == pytest.approx(W_SESSION_TAGS)
    assert [c.dish_id for c in search(idx, _ctx(session_weights={"weight:light": -1.0}))] == [2, 1]


def test_session_tag_weights_never_change_eligibility():
    idx = _light_index()
    w = {"weight:light": 1.0}
    assert _eligible(idx, _ctx(banned_d=[1], session_weights=w)) == [2]
    assert [c.dish_id for c in search(idx, _ctx(banned_d=[1], session_weights=w))] == [2]
    assert _eligible(idx, _ctx(required=["weight:light"], session_weights=w)) == [1]
    assert _eligible(idx, _ctx(excluded=["weight:light"], session_weights=w)) == [2]
    assert _eligible(idx, _ctx(session_weights={"weight:light": -1.0})) == [1, 2]


def test_unknown_weight_tag_is_ignored():
    idx = _light_index()
    s = score_all(idx, _ctx(session_weights={"weight:nothing": 1.0}))
    assert s.tolist() == [0.0, 0.0]
