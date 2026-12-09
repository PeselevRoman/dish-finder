import pytest

from app.index import CatalogIndex
from eval.metrics import (
    compliance,
    dish_tags,
    diversity,
    hit_at_2,
    hit_share,
    meets,
    ungrounded,
    ungrounded_rate,
)
from eval.scenarios import Rule
from tests.helpers import make_snapshot


def _index() -> CatalogIndex:
    emb = [1.0, 0.0]
    dishes = [
        {
            "id": 1,
            "restaurant_id": 1,
            "embedding": emb,
            "name": "Spicy Noodle Bowl",
            "description": "with peanut sauce",
            "price": 48.0,
            "tags": {"cuisine": ["thai"], "diet": ["vegan"], "spice": ["hot"]},
        },
        {
            "id": 2,
            "restaurant_id": 1,
            "embedding": emb,
            "name": "Margherita",
            "tags": {"cuisine": ["italian"], "dish_type": ["pizza"], "ingredient": ["tomato"]},
        },
        {
            "id": 5,
            "restaurant_id": 4,
            "embedding": emb,
            "name": "Skewers",
            "tags": {
                "diet": ["nut_free"],
                "dish_type": ["grilled_meat"],
                "temperature": ["hot_dish"],
                "ingredient": ["boiled egg noodle"],
                "flavor": ["sweet"],
            },
        },
        {
            "id": 3,
            "restaurant_id": 2,
            "embedding": emb,
            "name": "Soup",
            "tags": {"cuisine": ["thai"]},
        },
        {
            "id": 4,
            "restaurant_id": 3,
            "embedding": emb,
            "name": "Salad",
            "tags": {"cuisine": ["greek"]},
        },
    ]
    return CatalogIndex.from_snapshot(make_snapshot(dishes))


THAI = Rule(frozenset({"cuisine:thai"}), frozenset())
NOT_ITALIAN = Rule(frozenset(), frozenset({"cuisine:italian"}))


def test_dish_tags_and_meets():
    idx = _index()
    assert dish_tags(idx, 1) == {"cuisine:thai", "diet:vegan", "spice:hot"}
    assert meets(THAI, dish_tags(idx, 1))
    assert not meets(THAI, dish_tags(idx, 2))
    assert meets(NOT_ITALIAN, dish_tags(idx, 1))
    assert not meets(NOT_ITALIAN, dish_tags(idx, 2))
    assert meets(Rule(), dish_tags(idx, 2))


def test_compliance_is_share_of_dishes_meeting_must():
    idx = _index()
    assert compliance(idx, [1, 2], THAI) == 0.5
    assert compliance(idx, [], THAI) is None


def test_hit_at_2_only_looks_at_first_two():
    idx = _index()
    assert not hit_at_2(idx, [2, 4, 1], THAI)
    assert hit_at_2(idx, [2, 1, 4], THAI)
    assert not hit_at_2(idx, [], THAI)


def test_diversity_is_distinct_restaurants_over_dishes():
    idx = _index()
    assert diversity(idx, [1, 2, 3, 4]) == 0.75
    assert diversity(idx, [1, 2]) == 0.5
    assert diversity(idx, []) is None


def test_ungrounded_when_reason_names_a_fact_the_dish_lacks():
    assert ungrounded(_index(), 2, "A crisp vegan pizza")


def test_grounded_when_fact_is_a_dish_tag():
    assert not ungrounded(_index(), 2, "Classic Italian pizza with tomato")


def test_grounded_when_fact_is_only_in_name_or_description():
    idx = _index()
    # "noodles" is not a tag of dish 1; "noodle" is in its name, "peanut" in its description.
    assert not ungrounded(idx, 1, "Spicy noodle bowl with peanut sauce")


def test_reason_without_vocabulary_terms_is_grounded():
    assert not ungrounded(_index(), 2, "A good match for what you like")


def test_longest_term_wins_so_very_hot_is_not_also_hot():
    idx = _index()  # dish 1 has spice:hot only
    assert ungrounded(idx, 1, "Very hot and aromatic")


def test_price_figure_must_match_rounded_price():
    idx = _index()
    assert not ungrounded(idx, 1, "Only ₪48")
    assert ungrounded(idx, 1, "Only ₪99")


def test_ungrounded_rate():
    idx = _index()
    assert ungrounded_rate(idx, {2: "Italian pizza", 1: "A vegan Greek bowl"}) == pytest.approx(0.5)
    assert ungrounded_rate(idx, {}) is None


def test_meets_any_of_needs_at_least_one_listed_tag():
    idx = _index()
    spicy = Rule(any_of=frozenset({"spice:hot", "spice:very_hot"}))
    assert meets(spicy, dish_tags(idx, 1))  # dish 1 is spice:hot
    assert not meets(spicy, dish_tags(idx, 2))
    both = Rule(all_of=frozenset({"cuisine:thai"}), any_of=frozenset({"spice:very_hot"}))
    assert not meets(both, dish_tags(idx, 1))


def test_hyphenated_diet_claim_is_grounded_by_the_diet_tag():
    assert not ungrounded(_index(), 5, "A nut-free plate")


def test_claim_inside_a_longer_own_tag_is_grounded():
    idx = _index()
    assert not ungrounded(idx, 5, "Fried egg noodles")  # ingredient: boiled egg noodle
    assert not ungrounded(idx, 5, "Meat skewers")  # dish_type: grilled meat


def test_hot_dish_is_not_a_spice_claim():
    assert not ungrounded(_index(), 5, "Served hot")  # temperature: hot dish


def test_a_missing_flavor_is_still_ungrounded():
    assert ungrounded(_index(), 5, "A sweet and savory plate")  # only flavor:sweet


def test_hit_share_is_the_fraction_of_shown_dishes_meeting_the_hit_rule():
    idx = _index()
    assert hit_share(idx, [1, 2, 3, 4], THAI) == 0.5
    assert hit_share(idx, [], THAI) is None
