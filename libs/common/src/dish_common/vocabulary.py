"""Closed tag vocabulary shared by services."""

import json
import re
from enum import StrEnum
from importlib.resources import files


def _enum(name: str, values: str) -> type[StrEnum]:
    return StrEnum(name, {v: v for v in values.split()})


Cuisine = _enum(
    "Cuisine",
    "mexican indian chinese israeli thai american persian turkish italian georgian "
    "peruvian ethiopian japanese greek lebanese spanish korean french vietnamese moroccan",
)
Diet = _enum("Diet", "vegetarian vegan gluten_free kosher halal dairy_free nut_free")
Spice = _enum("Spice", "none mild medium hot very_hot")
Temperature = _enum("Temperature", "hot_dish cold_dish")
Weight = _enum("Weight", "light heavy")
Flavor = _enum("Flavor", "savory sweet sour umami smoky herby rich")
Price = _enum("Price", "budget mid premium")
DishType = _enum(
    "DishType",
    "pizza pasta salad soup burger sandwich wrap noodles rice_dish curry stew "
    "grilled_meat seafood dumplings bread appetizer dessert breakfast other",
)


def _load_ingredients() -> list[str]:
    raw = files("dish_common").joinpath("data/ingredients.json").read_text(encoding="utf-8")
    return sorted(json.loads(raw))


Ingredient = StrEnum("Ingredient", {n: n for n in _load_ingredients()})
_INGREDIENT_VALUES = frozenset(m.value for m in Ingredient)


class TagGroup(StrEnum):
    cuisine = "cuisine"
    diet = "diet"
    spice = "spice"
    temperature = "temperature"
    weight = "weight"
    flavor = "flavor"
    price = "price"
    dish_type = "dish_type"
    ingredient = "ingredient"


GROUP_ENUMS: dict[TagGroup, type[StrEnum]] = {
    TagGroup.cuisine: Cuisine,
    TagGroup.diet: Diet,
    TagGroup.spice: Spice,
    TagGroup.temperature: Temperature,
    TagGroup.weight: Weight,
    TagGroup.flavor: Flavor,
    TagGroup.price: Price,
    TagGroup.dish_type: DishType,
    TagGroup.ingredient: Ingredient,
}

_SYNONYMS = {
    "coriander": "cilantro",
    "fresh coriander": "cilantro",
    "scallion": "green onion",
    "aubergine": "eggplant",
    "courgette": "zucchini",
    "garbanzo": "chickpea",
}


_SINGULAR_EXCEPTIONS = {
    "molasses": "molasses",
    "chilies": "chili",
    "chilli": "chili",
    "chillies": "chili",
    "leaves": "leaf",
    "cookies": "cookie",
    "brownies": "brownie",
    "smoothies": "smoothie",
}


def _singularize(word: str) -> str:
    if word in _SINGULAR_EXCEPTIONS:
        return _SINGULAR_EXCEPTIONS[word]
    if len(word) <= 3:
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("oes", "ches", "shes", "sses", "xes")):
        return word[:-2]
    if word.endswith("s") and not word.endswith(("ss", "us")):
        return word[:-1]
    return word


def normalize_name(raw: str) -> str:
    """Lowercase, trim, collapse whitespace, singularize, apply synonyms. No vocabulary check."""
    text = re.sub(r"\s+", " ", raw.strip().lower())
    if not text:
        return text
    head, _, last = text.rpartition(" ")
    text = f"{head} {_singularize(last)}".strip()
    return _SYNONYMS.get(text, text)


def normalize_ingredient(raw: str) -> str | None:
    name = normalize_name(raw)
    return name if name in _INGREDIENT_VALUES else None
