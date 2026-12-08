import numpy as np
from hypothesis import given
from hypothesis import strategies as st

from app.clients import ProfileData
from app.feedback import (
    ALPHA,
    BETA,
    THUMB_STEP,
    adjust_tag_weights,
    dish_tag_list,
    is_eligible,
    relax,
    rocchio,
    thumb_nudges,
)
from app.index import CatalogIndex
from tests.helpers import make_snapshot


def _cos(a, b):
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))


def test_rocchio_up_moves_toward_dish():
    want = np.array([1.0, 0.0, 0.0])
    dish = np.array([0.0, 1.0, 0.0])
    out = rocchio(want, dish, "up")
    assert _cos(out, dish) > _cos(want, dish)
    assert np.isclose(np.linalg.norm(out), 1.0)


def test_rocchio_down_moves_away():
    want = np.array([1.0, 1.0, 0.0])
    dish = np.array([0.0, 1.0, 0.0])
    out = rocchio(want, dish, "down")
    assert _cos(out, dish) < _cos(want, dish)
    assert np.isclose(np.linalg.norm(out), 1.0)


def test_rocchio_up_from_none_is_dish_vector():
    out = rocchio(None, np.array([3.0, 4.0]), "up")
    assert np.allclose(out, [0.6, 0.8])


def test_rocchio_down_from_none_is_none():
    assert rocchio(None, np.array([3.0, 4.0]), "down") is None


def test_rocchio_zero_result_keeps_old_vector():
    dish = np.array([1.0, 0.5, 0.25])
    want = BETA * dish
    out = rocchio(want, dish, "down")
    assert np.array_equal(out, want)


def test_rocchio_shape_mismatch_keeps_old_vector():
    want = np.array([1.0, 0.0])
    out = rocchio(want, np.array([1.0, 0.0, 0.0]), "up")
    assert np.array_equal(out, want)


def test_constants():
    assert ALPHA == 0.4 and BETA == 0.4


def test_adjust_tag_weights_steps_and_clamps():
    start: dict[str, float] = {}
    once = adjust_tag_weights(start, ["a:b"], "up")
    assert once == {"a:b": 0.5}
    assert start == {}
    twice = adjust_tag_weights(once, ["a:b"], "up")
    assert twice == {"a:b": 1.0}
    assert adjust_tag_weights(twice, ["a:b"], "up") == {"a:b": 1.0}
    assert adjust_tag_weights(twice, ["a:b"], "down") == {"a:b": 0.5}
    assert once == {"a:b": 0.5}


def test_dish_tag_list_sorted():
    assert dish_tag_list({"taste": ["spicy", "sweet"], "diet": ["vegan"]}) == [
        "diet:vegan",
        "taste:spicy",
        "taste:sweet",
    ]


def test_relax_clears_required_excluded_and_negative_weights():
    req, exc, weights = relax(["x:y"], ["z:w"], {"a:b": -1.0, "c:d": 0.0, "e:f": 0.5})
    assert req == frozenset() and exc == frozenset()
    assert weights == {"c:d": 0.0, "e:f": 0.5}


def _index():
    return CatalogIndex.from_snapshot(
        make_snapshot(
            [
                {"id": 1, "restaurant_id": 1, "embedding": [1.0, 0.0]},
                {"id": 2, "restaurant_id": 2, "embedding": [0.0, 1.0]},
                {
                    "id": 3,
                    "restaurant_id": 3,
                    "embedding": [1.0, 1.0],
                    "tags": {"ingredient": ["peanut"]},
                },
            ]
        )
    )


def _profile(hard=()):
    return ProfileData.model_validate(
        {"favorites": [], "hard_prefs": list(hard), "preferables": []}
    )


def test_is_eligible_when_no_bans():
    assert is_eligible(_index(), _profile(), 1)


def test_is_eligible_false_for_banned_dish():
    p = _profile([{"type": "banned_dish", "value": "1"}])
    assert not is_eligible(_index(), p, 1)
    assert is_eligible(_index(), p, 2)


def test_is_eligible_false_for_banned_restaurant():
    p = _profile([{"type": "banned_restaurant", "value": "2"}])
    assert not is_eligible(_index(), p, 2)


def test_is_eligible_false_for_hated_ingredient():
    p = _profile([{"type": "hated_ingredient", "value": "peanut"}])
    assert not is_eligible(_index(), p, 3)
    assert is_eligible(_index(), p, 1)


def test_is_eligible_ignores_session_shown():
    # shown dishes of some session do not matter: the function takes no shown input
    assert is_eligible(_index(), _profile(), 2)


def test_is_eligible_false_for_unknown_id():
    assert not is_eligible(_index(), _profile(), 999)


finite = st.floats(min_value=-1e6, max_value=1e6, allow_nan=False, allow_infinity=False)


@given(
    st.integers(1, 6).flatmap(
        lambda n: st.tuples(
            st.none() | st.lists(finite, min_size=n, max_size=n),
            st.lists(finite, min_size=n, max_size=n),
            st.sampled_from(["up", "down"]),
        )
    )
)
def test_rocchio_property(args):
    want, dish, rating = args
    w = None if want is None else np.array(want)
    out = rocchio(w, np.array(dish), rating)
    if out is not None:
        assert out.shape == np.array(dish).shape
        assert np.all(np.isfinite(out))
        norm = np.linalg.norm(out)
        assert np.isclose(norm, 1.0) or (w is not None and np.array_equal(out, w))


_THUMB_TAGS = [
    "cuisine:italian",
    "dish_type:pasta",
    "ingredient:garlic",
    "ingredient:basil",
    "diet:vegan",
    "price:cheap",
]


def test_thumb_nudges_steps_and_signs():
    assert THUMB_STEP == {"cuisine": 0.06, "dish_type": 0.04, "ingredient": 0.02}
    up = thumb_nudges(_THUMB_TAGS, "up")
    assert up == [
        ("cuisine:italian", 0.06),
        ("dish_type:pasta", 0.04),
        ("ingredient:basil", 0.02),
        ("ingredient:garlic", 0.02),
    ]
    assert thumb_nudges(_THUMB_TAGS, "down") == [(t, -d) for t, d in up]


def test_thumb_nudges_cap_is_deterministic():
    tags = ["diet:vegan", "price:cheap", "dish_type:pasta", "cuisine:italian"]
    tags += [f"ingredient:i{n:02d}" for n in range(50)]
    out = thumb_nudges(reversed(tags), "up")
    assert len(out) == 40
    assert [t for t, _ in out[:2]] == ["cuisine:italian", "dish_type:pasta"]
    assert [t for t, _ in out[2:]] == [f"ingredient:i{n:02d}" for n in range(38)]


def test_thumb_nudges_under_cap_is_unchanged():
    tags = ["cuisine:italian", "dish_type:pasta"] + [f"ingredient:i{n:02d}" for n in range(38)]
    assert len(thumb_nudges(tags, "down")) == 40
    assert thumb_nudges(tags[:5], "down") == [
        ("cuisine:italian", -0.06),
        ("dish_type:pasta", -0.04),
        ("ingredient:i00", -0.02),
        ("ingredient:i01", -0.02),
        ("ingredient:i02", -0.02),
    ]


def test_rocchio_normalizes_a_tiny_vector():
    out = rocchio(None, np.array([2.0639082900313585e-162]), "up")
    assert out is not None and np.isclose(np.linalg.norm(out), 1.0)
