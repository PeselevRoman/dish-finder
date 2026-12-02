import pytest
from pydantic import BaseModel, ValidationError

from dish_common.vocabulary import (
    GROUP_ENUMS,
    Spice,
    TagGroup,
    normalize_ingredient,
    normalize_name,
)


def test_group_enums_cover_every_group():
    assert set(GROUP_ENUMS) == set(TagGroup)
    assert {g.value for g in TagGroup} == {
        "cuisine", "diet", "spice", "temperature", "weight",
        "flavor", "price", "dish_type", "ingredient",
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
