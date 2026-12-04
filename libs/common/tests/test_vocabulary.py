import pytest
from pydantic import BaseModel, ValidationError

from dish_common.vocabulary import (
    GROUP_ENUMS,
    Ingredient,
    Spice,
    TagGroup,
    normalize_ingredient,
    normalize_name,
)


def test_group_enums_cover_every_group():
    assert set(GROUP_ENUMS) == set(TagGroup)
    assert {g.value for g in TagGroup} == {
        "cuisine",
        "diet",
        "spice",
        "temperature",
        "weight",
        "flavor",
        "price",
        "dish_type",
        "ingredient",
    }


def test_normalize_collapses_plural_and_case():
    assert normalize_ingredient(" Onions ") == "onion"
    assert normalize_ingredient("tomatoes") == "tomato"


def test_normalize_unknown_ingredient_returns_none():
    assert normalize_ingredient("dragonfruit foam") is None


def test_normalize_name_does_not_check_membership():
    assert normalize_name("Dragonfruit Foam ") == "dragonfruit foam"


def test_pydantic_rejects_value_outside_vocabulary():
    class M(BaseModel):
        spice: Spice

    assert M(spice="very_hot").spice is Spice.very_hot
    with pytest.raises(ValidationError):
        M(spice="scorching")


def test_every_json_ingredient_is_a_member_including_multi_word():
    import json
    from importlib.resources import files

    names = json.loads(files("dish_common").joinpath("data/ingredients.json").read_text())
    assert all(Ingredient(n) for n in names)
    assert Ingredient("green onion") == "green onion"
    assert normalize_ingredient("Scallion") == "green onion"


def test_singularizer_edge_cases():
    assert normalize_name("chilies") == "chili"
    assert normalize_name("cookies") == "cookie"
    assert normalize_name("cherries") == "cherry"
    assert normalize_name("molasses") == "molasses"
    assert normalize_name("onions") == "onion"
    assert normalize_name("tomatoes") == "tomato"


def test_synonym_coriander_to_cilantro():
    assert normalize_ingredient("coriander") == "cilantro"


def test_leaves_become_leaf():
    assert normalize_name("Grape Leaves") == "grape leaf"
    assert normalize_name("lime leaves") == "lime leaf"
    assert normalize_name("bay leaves") == "bay leaf"
    assert normalize_name("curry leaves") == "curry leaf"


def test_other_plurals_unchanged():
    assert normalize_name("olives") == "olive"
    assert normalize_name("cloves") == "clove"
    assert normalize_name("chives") == "chive"
    assert normalize_name("tomatoes") == "tomato"
    assert normalize_name("onions") == "onion"


def test_chilli_merges_into_chili():
    assert normalize_name("chilli") == "chili"
    assert normalize_name("chillies") == "chili"
    assert normalize_name("red chilli") == "red chili"
    assert normalize_name("chili") == "chili"
