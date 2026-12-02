from collections import Counter

from dish_common.vocabulary import Cuisine

from app.seed.restaurants import TOP_CUISINES, assign, build_restaurants

from .conftest import make_dish

ALL = list(Cuisine)


def test_restaurants_count_unique_and_deterministic():
    specs = build_restaurants(ALL)
    assert len(specs) == 50
    assert len({s.name for s in specs}) == 50
    assert all(0 < len(s.name) <= 40 for s in specs)
    assert [s.id for s in specs] == list(range(1, 51))
    counts = Counter(s.cuisine for s in specs)
    for c in ALL:
        assert counts[c] == (3 if c.value in TOP_CUISINES else 2)
    assert specs == build_restaurants(list(reversed(ALL)))


def test_every_dish_is_assigned_inside_its_cuisine():
    specs = build_restaurants(ALL)
    by_id = {s.id: s for s in specs}
    dishes = [make_dish(i, cuisine=c.value.capitalize()) for i, c in enumerate(ALL * 7, start=1)]
    mapping = assign(dishes, specs)
    assert set(mapping) == {d.dish_id for d in dishes}
    for d in dishes:
        assert by_id[mapping[d.dish_id]].cuisine.value == d.cuisine.lower()
    per_rest = Counter(mapping.values())
    for c in ALL:
        sizes = [per_rest[s.id] for s in specs if s.cuisine is c]
        assert max(sizes) - min(sizes) <= 1
