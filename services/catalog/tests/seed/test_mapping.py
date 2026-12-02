import pytest
from dish_common.vocabulary import Cuisine, Diet, Flavor, Price, Spice

from app.seed.mapping import map_cuisine, map_diet, map_flavor, map_price, map_spice


def test_map_spice_very_hot():
    assert map_spice("very hot") is Spice.very_hot
    assert map_spice("mild") is Spice.mild


def test_map_flavor_tangy_and_spicy():
    assert map_flavor("tangy") is Flavor.sour
    assert map_flavor("spicy") is Flavor.savory
    assert map_flavor("umami") is Flavor.umami


def test_map_flavor_unknown_raises():
    with pytest.raises(ValueError):
        map_flavor("bitter")


def test_map_diet_none_is_empty():
    assert map_diet("none") == set()
    assert map_diet("") == set()
    assert map_diet("gluten-free|nut-free|dairy-free") == {
        Diet.gluten_free,
        Diet.nut_free,
        Diet.dairy_free,
    }


def test_map_price_and_cuisine():
    assert map_price("premium") is Price.premium
    assert map_cuisine("Georgian") is Cuisine.georgian
