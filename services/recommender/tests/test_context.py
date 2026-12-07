import logging

import numpy as np
import pytest
from dish_common import UnavailableError

from app.clients import ProfileData
from app.context import build_context, want_vector
from app.domain import SessionTags
from app.index import CatalogIndex
from tests.helpers import make_snapshot


def _index(dishes):
    return CatalogIndex.from_snapshot(make_snapshot(dishes))


def _dish(i, emb, rid=1):
    return {"id": i, "restaurant_id": rid, "embedding": emb}


def _tags():
    return SessionTags(frozenset(), frozenset(), frozenset())


def _profile(favorites=(), hard=(), pref=()):
    return ProfileData.model_validate(
        {"favorites": list(favorites), "hard_prefs": list(hard), "preferables": list(pref)}
    )


def test_want_vector_uses_only_favorites_in_the_index():
    idx = _index([_dish(1, [1.0, 0.0]), _dish(2, [0.0, 1.0])])
    vec = want_vector(idx, [1, 999])
    assert vec is not None
    assert np.allclose(vec, [1.0, 0.0])


def test_want_vector_is_normalized_mean():
    idx = _index([_dish(1, [1.0, 0.0]), _dish(2, [0.0, 1.0])])
    vec = want_vector(idx, [1, 2])
    assert np.isclose(np.linalg.norm(vec), 1.0)


def test_no_favorites_found_gives_none():
    idx = _index([_dish(1, [1.0, 0.0])])
    assert want_vector(idx, [5, 6]) is None
    assert want_vector(idx, []) is None


def test_zero_mean_gives_none():
    idx = _index([_dish(1, [1.0, 0.0]), _dish(2, [-1.0, 0.0])])
    assert want_vector(idx, [1, 2]) is None


def test_empty_index_gives_none():
    idx = CatalogIndex.from_snapshot(make_snapshot([]))
    assert want_vector(idx, [1]) is None


def _cuisine_dish(i, emb, cuisine):
    return {**_dish(i, emb), "tags": {"cuisine": [cuisine]}}


def _cuisine_index():
    return _index(
        [
            _cuisine_dish(1, [1.0, 0.0], "italian"),
            _cuisine_dish(2, [0.0, 1.0], "thai"),
            _cuisine_dish(3, [1.0, 0.0], "thai"),
        ]
    )


def test_cuisines_only_gives_centroid_direction():
    vec = want_vector(_cuisine_index(), [], ["thai"])
    assert vec is not None
    assert np.allclose(vec, np.array([1.0, 1.0]) / np.sqrt(2))


def test_favorites_and_cuisines_average_equally_by_part():
    # favorites part = [1, 0]; thai centroid = [0.5, 0.5]; mean = [0.75, 0.25]
    vec = want_vector(_cuisine_index(), [1], ["thai"])
    expected = np.array([0.75, 0.25])
    assert np.allclose(vec, expected / np.linalg.norm(expected))


def test_cuisine_without_dishes_is_skipped():
    idx = _cuisine_index()
    assert np.allclose(want_vector(idx, [1], ["french"]), [1.0, 0.0])
    assert want_vector(idx, [], ["french"]) is None


def test_unknown_cuisine_is_skipped():
    idx = _cuisine_index()
    assert np.allclose(want_vector(idx, [1], ["not a cuisine!"]), [1.0, 0.0])
    assert want_vector(idx, [], ["not a cuisine!", ""]) is None


def test_no_inputs_returns_none():
    assert want_vector(_cuisine_index(), [], []) is None
    assert want_vector(_cuisine_index(), []) is None


def test_stored_want_vec_with_wrong_dimension_is_ignored(caplog):
    idx = _index([_dish(1, [1.0, 0.0])])
    with caplog.at_level(logging.WARNING):
        ctx = build_context(idx, _profile(), _tags(), np.array([1.0, 0.0, 0.0]), [])
    assert ctx.want_vec is None
    assert caplog.records


def test_want_vec_non_1d_is_ignored():
    idx = _index([_dish(1, [1.0, 0.0])])
    assert build_context(idx, _profile(), _tags(), np.ones((1, 2)), []).want_vec is None


def test_matching_want_vec_is_kept():
    idx = _index([_dish(1, [1.0, 0.0])])
    v = np.array([0.0, 1.0])
    assert np.array_equal(build_context(idx, _profile(), _tags(), v, []).want_vec, v)


def test_build_context_maps_every_profile_field():
    idx = _index([_dish(1, [1.0, 0.0])])
    profile = _profile(
        favorites=[1],
        hard=[
            {"type": "banned_restaurant", "value": "7"},
            {"type": "banned_dish", "value": "9"},
            {"type": "hated_ingredient", "value": "cilantro"},
        ],
        pref=[
            {"type": "tag", "value": "cuisine:italian", "weight": 0.5},
            {"type": "restaurant", "value": "3", "weight": -0.25},
            {"type": "dish", "value": "1", "weight": 1.0},
        ],
    )
    tags = SessionTags(frozenset({"a:b"}), frozenset(), frozenset())
    ctx = build_context(idx, profile, tags, None, [4, 5])
    assert ctx.exclusions.banned_restaurants == frozenset({7})
    assert ctx.exclusions.banned_dishes == frozenset({9})
    assert ctx.exclusions.hated_ingredients == frozenset({"cilantro"})
    assert ctx.long_term.tag_weights == {"cuisine:italian": 0.5}
    assert ctx.long_term.restaurant_weights == {3: -0.25}
    assert ctx.session_tags is tags
    assert ctx.shown == frozenset({4, 5})
    assert ctx.want_vec is None


@pytest.mark.parametrize("kind", ["banned_dish", "banned_restaurant"])
def test_non_numeric_ban_value_fails_closed(kind, caplog):
    idx = _index([_dish(1, [1.0, 0.0])])
    profile = _profile(hard=[{"type": kind, "value": "secret-xyz"}])
    with caplog.at_level(logging.WARNING), pytest.raises(UnavailableError) as err:
        build_context(idx, profile, _tags(), None, [])
    assert "secret" not in str(err.value)
    assert "secret" not in caplog.text


def test_unknown_hard_pref_type_fails_closed():
    idx = _index([_dish(1, [1.0, 0.0])])
    profile = _profile(hard=[{"type": "banned_cuisine_secret", "value": "7"}])
    with pytest.raises(UnavailableError) as err:
        build_context(idx, profile, _tags(), None, [])
    assert "secret" not in str(err.value)


def test_bad_or_unknown_preferable_is_ignored():
    idx = _index([_dish(1, [1.0, 0.0])])
    profile = _profile(
        pref=[
            {"type": "restaurant", "value": "oops-secret", "weight": 1.0},
            {"type": "mystery", "value": "x", "weight": 1.0},
        ]
    )
    ctx = build_context(idx, profile, _tags(), None, [])
    assert ctx.long_term.restaurant_weights == {}
    assert ctx.long_term.tag_weights == {}


def test_build_context_passes_session_tag_weights():
    idx = _index([_dish(1, [1.0, 0.0])])
    ctx = build_context(idx, _profile(), _tags(), None, [], {"weight:light": 1.0})
    assert dict(ctx.session_tag_weights) == {"weight:light": 1.0}


def test_build_context_session_tag_weights_default_empty():
    idx = _index([_dish(1, [1.0, 0.0])])
    assert dict(build_context(idx, _profile(), _tags(), None, []).session_tag_weights) == {}
    assert dict(build_context(idx, _profile(), _tags(), None, [], None).session_tag_weights) == {}
