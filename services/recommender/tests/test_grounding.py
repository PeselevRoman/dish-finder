"""The shared reason check: a reason may only state facts the dish's catalog data has."""

from app.grounding import dish_tags, ungrounded
from app.index import CatalogIndex
from tests.helpers import make_snapshot


def _index() -> CatalogIndex:
    dishes = [
        {
            "id": 1,
            "restaurant_id": 1,
            "embedding": [1.0, 0.0],
            "name": "Caesar Salad",
            "restaurant_name": "Green Bar",
            "price": 40,
            "tags": {"cuisine": ["american"], "dish_type": ["salad"]},
        }
    ]
    return CatalogIndex.from_snapshot(make_snapshot(dishes))


def test_dish_tags_are_group_value_strings():
    assert dish_tags(_index(), 1) == frozenset({"cuisine:american", "dish_type:salad"})


def test_reason_with_an_ingredient_the_dish_lacks_is_ungrounded():
    assert ungrounded(_index(), 1, "A salad with cheese")


def test_reason_with_only_the_dishs_own_facts_is_grounded():
    assert not ungrounded(_index(), 1, "A classic American salad")
