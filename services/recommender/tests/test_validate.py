import numpy as np

from app.domain import Candidate, Context, Exclusions, LongTerm, SessionTags
from app.index import CatalogIndex
from app.search import SHORTLIST_SIZE, search
from app.suggest import pick_suggestions
from app.validate import score_order_picks, validate_picks
from tests.helpers import make_snapshot


def _dish(i, rid):
    return {"id": i, "restaurant_id": rid, "embedding": [1.0, 0.0], "tags": {}}


def _index(dishes):
    return CatalogIndex.from_snapshot(make_snapshot(dishes))


def _ctx(banned_d=(), banned_r=(), shown=()):
    return Context(
        Exclusions(frozenset(banned_r), frozenset(banned_d), frozenset()),
        SessionTags(frozenset(), frozenset(), frozenset()),
        LongTerm({}, {}),
        np.array([1.0, 0.0]),
        frozenset(shown),
    )


def _cands(index, ids):
    return [Candidate(i, int(index.restaurant_ids[index.row_of(i)]), 1.0) for i in ids]


def _setup():
    idx = _index([_dish(i, i) for i in range(1, 7)])
    return idx, _ctx()


def _ids(result):
    return [c.dish_id for c in result]


def test_unknown_id_dropped():
    idx, ctx = _setup()
    assert _ids(validate_picks(idx, ctx, _cands(idx, [1, 2]), [999, 2, -1], 5)) == [2]


def test_duplicate_dropped():
    idx, ctx = _setup()
    assert _ids(validate_picks(idx, ctx, _cands(idx, [1, 2]), [2, 2, 1, 2], 5)) == [2, 1]


def test_non_shortlist_id_dropped():
    idx, ctx = _setup()
    assert _ids(validate_picks(idx, ctx, _cands(idx, [1, 2]), [3, 1], 5)) == [1]


def test_shown_id_dropped_even_in_shortlist():
    idx = _index([_dish(i, i) for i in range(1, 4)])
    ctx = _ctx(shown=[1])
    assert _ids(validate_picks(idx, ctx, _cands(idx, [1, 2]), [1, 2], 5)) == [2]


def test_banned_dish_dropped_even_in_hand_built_shortlist():
    idx = _index([_dish(i, i) for i in range(1, 4)])
    ctx = _ctx(banned_d=[1])
    assert _ids(validate_picks(idx, ctx, _cands(idx, [1, 2]), [1, 2], 5)) == [2]


def test_banned_restaurant_dropped_even_in_hand_built_shortlist():
    idx = _index([_dish(1, 1), _dish(2, 2)])
    ctx = _ctx(banned_r=[1])
    assert _ids(validate_picks(idx, ctx, _cands(idx, [1, 2]), [1, 2], 5)) == [2]


def test_second_dish_of_one_restaurant_dropped_when_enough_restaurants():
    idx = _index([_dish(1, 1), _dish(2, 1), _dish(3, 2)])
    result = validate_picks(idx, _ctx(), _cands(idx, [1, 2, 3]), [2, 1, 3], 2)
    assert _ids(result) == [2, 3]


def test_same_restaurant_dishes_used_only_to_reach_count():
    idx = _index([_dish(1, 1), _dish(2, 1), _dish(3, 1), _dish(4, 1), _dish(5, 2)])
    cands = _cands(idx, [1, 2, 3, 4, 5])
    result = validate_picks(idx, _ctx(), cands, [1, 2, 3, 4, 5], 3)
    assert _ids(result) == [1, 5, 2]
    assert _ids(validate_picks(idx, _ctx(), cands, [1, 2, 3, 4, 5], 2)) == [1, 5]


def test_count_is_reached_from_one_restaurant():
    idx = _index([_dish(i, 1) for i in range(1, 6)])
    cands = _cands(idx, [1, 2, 3, 4, 5])
    assert _ids(validate_picks(idx, _ctx(), cands, [3, 1, 5], 3)) == [3, 1, 5]
    assert _ids(validate_picks(idx, _ctx(), cands, [], 3)) == []
    assert _ids(pick_suggestions(idx, _ctx(), 3)) == [1, 2, 3]
    assert _ids(pick_suggestions(idx, _ctx(), 8)) == [1, 2, 3, 4, 5]


def test_relaxed_pass_still_rejects_banned_shown_unknown_duplicate_and_non_shortlist():
    idx = _index([_dish(i, 1) for i in range(1, 10)] + [_dish(20, 2)])
    ctx = _ctx(banned_d=[2], shown=[3])
    cands = _cands(idx, [1, 2, 3, 4, 5, 6, 20])  # 7, 8, 9 are eligible but not shortlisted
    picks = [2, 3, 7, 8, 999, -1, 20, 20, 4, 4, *GARBAGE, 1, 1]
    result = validate_picks(idx, ctx, cands, picks, 5)
    assert _ids(result) == [20, 4, 1]
    assert validate_picks(idx, ctx, cands, picks, 2) == result[:2]
    banned_restaurant = validate_picks(idx, _ctx(banned_r=[2]), cands, picks, 5)
    assert _ids(banned_restaurant) == [2, 3, 4, 1]


def test_count_respected():
    idx, ctx = _setup()
    assert _ids(validate_picks(idx, ctx, _cands(idx, [1, 2, 3, 4]), [4, 3, 2, 1], 2)) == [4, 3]


def test_order_preserved():
    idx, ctx = _setup()
    assert _ids(validate_picks(idx, ctx, _cands(idx, [1, 2, 3]), [3, 1, 2], 5)) == [3, 1, 2]


def test_score_order_picks():
    cands = [Candidate(5, 1, 0.9), Candidate(2, 2, 0.5)]
    assert score_order_picks(cands) == [5, 2]


def test_raising_picker_falls_back_to_score_order():
    idx, ctx = _setup()

    def boom(_):
        raise RuntimeError("llm down")

    expected = _ids(search(idx, ctx, SHORTLIST_SIZE))[:3]
    assert _ids(pick_suggestions(idx, ctx, 3, boom)) == expected


def test_picker_picks_first_then_topped_up_by_score():
    idx, ctx = _setup()
    expected_first = _ids(search(idx, ctx, SHORTLIST_SIZE))[-1]
    result = pick_suggestions(idx, ctx, 3, lambda _c: [expected_first])
    assert len(result) == 3 and result[0].dish_id == expected_first


def test_no_picker_uses_score_order():
    idx, ctx = _setup()
    assert _ids(pick_suggestions(idx, ctx, 2)) == _ids(search(idx, ctx, SHORTLIST_SIZE))[:2]


GARBAGE = [[1], {"id": 2}, 1.0, True, False, -3, None, "2", (2,), 10**30]


def test_garbage_picks_dropped_by_validator():
    idx, ctx = _setup()
    result = validate_picks(idx, ctx, _cands(idx, [1, 2]), GARBAGE + [2], 5)
    assert _ids(result) == [2]


def test_garbage_picker_falls_to_score_order():
    idx, ctx = _setup()
    expected = _ids(search(idx, ctx, SHORTLIST_SIZE))[:3]
    assert _ids(pick_suggestions(idx, ctx, 3, lambda _c: GARBAGE)) == expected


def test_huge_pick_list():
    idx, ctx = _setup()
    result = pick_suggestions(idx, ctx, 3, lambda _c: [999] * 100_000 + [-1] * 100_000)
    assert len(result) == 3


def test_non_iterable_picker_result_treated_as_nothing():
    idx, ctx = _setup()
    expected = _ids(search(idx, ctx, SHORTLIST_SIZE))[:2]
    assert _ids(pick_suggestions(idx, ctx, 2, lambda _c: 5)) == expected


def test_count_zero_or_negative_returns_empty():
    idx, ctx = _setup()
    assert validate_picks(idx, ctx, _cands(idx, [1, 2]), [1, 2], 0) == []
    assert validate_picks(idx, ctx, _cands(idx, [1, 2]), [1, 2], -1) == []
    assert pick_suggestions(idx, ctx, 0) == []


def test_picker_mutating_its_input_cannot_forge_shortlist():
    idx = _index([_dish(i, i) for i in range(1, 15)])
    ctx = _ctx()
    shortlist = set(_ids(search(idx, ctx, SHORTLIST_SIZE)))
    outside = next(i for i in range(1, 15) if i not in shortlist)

    def mutate(cands):
        try:
            cands.append(Candidate(outside, outside, 9.0))
        except AttributeError:
            pass
        return [outside]

    result = pick_suggestions(idx, ctx, 5, mutate)
    assert outside not in _ids(result)
    assert set(_ids(result)) <= shortlist


def test_forged_restaurant_id_cannot_defeat_dedupe():
    idx = _index([_dish(1, 1), _dish(2, 1), _dish(3, 2)])
    forged = [Candidate(1, 1, 1.0), Candidate(2, 99, 1.0), Candidate(3, 2, 1.0)]
    # the first pass trusts the index, not the forged id: dish 2 is a repeat of restaurant 1
    assert _ids(validate_picks(idx, _ctx(), forged, [1, 2, 3], 2)) == [1, 3]
    assert _ids(validate_picks(idx, _ctx(), forged, [1, 2, 3], 3)) == [1, 3, 2]
