"""The shared reason check: a reason may only state facts the dish's catalog data has."""

import pytest

from app.grounding import dish_tags, ungrounded
from app.index import CatalogIndex
from tests.helpers import make_snapshot


def _index(**kw) -> CatalogIndex:
    dish = {
        "id": 1,
        "restaurant_id": 1,
        "embedding": [1.0, 0.0],
        "name": "Tofu Curry",
        "restaurant_name": "Burger Bar",
        "price": 45.5,
        "tags": {
            "cuisine": ["indian"],
            "diet": ["vegan"],
            "spice": ["mild"],
            "ingredient": ["tofu"],
        },
    }
    dish.update(kw)
    return CatalogIndex.from_snapshot(make_snapshot([dish]))


def test_dish_tags_are_group_value_strings():
    assert "cuisine:indian" in dish_tags(_index(), 1)


def test_reason_with_an_ingredient_the_dish_lacks_is_ungrounded():
    assert ungrounded(_index(), 1, "A curry with cheese")


def test_reason_with_only_the_dishs_own_facts_is_grounded():
    assert not ungrounded(_index(), 1, "A vegan Indian curry with tofu")


@pytest.mark.parametrize(
    "reason",
    [
        "A vegan curry with no meat, as you asked",
        "Meat-free and mild",
        "No cheese, as you asked",
        "A tofu dish, not pork",
        "Tofu curry without cilantro",
    ],
)
def test_a_negated_claim_is_not_a_claim(reason):
    assert not ungrounded(_index(), 1, reason)


def test_a_claim_next_to_an_unrelated_negation_is_still_checked():
    assert ungrounded(_index(), 1, "No peanuts here, and it comes with cheese")


def test_the_restaurant_name_is_grounded():
    assert not ungrounded(_index(), 1, "A fresh dish from Burger Bar")


def test_an_allowed_phrase_such_as_a_favorite_dish_name_is_not_a_claim():
    reason = "Unlike your favorite Margherita Pizza, a lighter vegan curry"
    assert ungrounded(_index(), 1, reason)
    assert not ungrounded(_index(), 1, reason, allowed=("Margherita Pizza",))


def test_an_allowed_phrase_does_not_excuse_a_claim_outside_it():
    assert ungrounded(
        _index(), 1, "Like your Margherita Pizza, with cheese", allowed=("Margherita Pizza",)
    )


@pytest.mark.parametrize(
    ("reason", "price"),
    [
        ("₪45 for a vegan curry", 45.5),
        ("Only 45.5 ₪", 45.5),
        ("₪46, cheaper than ₪60 dishes", 45.5),
        ("45 shekels", 45.5),
    ],
)
def test_a_price_within_one_shekel_is_grounded(reason, price):
    assert not ungrounded(_index(price=price), 1, reason)


@pytest.mark.parametrize(
    "reason", ["Only ₪30", "Only 30 shekels", "99₪ for a vegan curry", "30 NIS"]
)
def test_a_wrong_price_is_ungrounded_in_any_common_notation(reason):
    assert ungrounded(_index(price=45.5), 1, reason)


def test_spicy_wording_needs_a_spicy_dish():
    assert ungrounded(_index(), 1, "Super spicy curry")
    assert ungrounded(_index(), 1, "A fiery curry")
    hot = {"cuisine": ["indian"], "spice": ["hot"], "ingredient": ["tofu"]}
    assert not ungrounded(_index(tags=hot), 1, "Super spicy curry")


@pytest.mark.parametrize(
    "reason", ["A quick stir-fry of tofu", "Deep-fried tofu curry", "A pan fried tofu dish"]
)
def test_a_cooking_method_is_not_the_fry_ingredient(reason):
    assert not ungrounded(_index(), 1, reason)
