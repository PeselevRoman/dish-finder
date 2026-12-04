"""MenuVision value to closed-vocabulary mapping."""

from dish_common.vocabulary import Cuisine, Diet, Flavor, Price, Spice

_FLAVOR = {
    "savory": "savory",
    "rich": "rich",
    "sweet": "sweet",
    "spicy": "savory",
    "tangy": "sour",
    "herby": "herby",
    "umami": "umami",
    "smoky": "smoky",
}


def map_diet(raw: str) -> set[Diet]:
    out: set[Diet] = set()
    for part in raw.split("|"):
        tag = part.strip().lower().replace("-", "_")
        if tag and tag != "none":
            out.add(Diet(tag))
    return out


def map_spice(raw: str) -> Spice:
    return Spice(raw.strip().lower().replace(" ", "_"))


def map_flavor(raw: str) -> Flavor:
    key = raw.strip().lower()
    if key not in _FLAVOR:
        raise ValueError(f"unknown flavor_profile: {raw!r}")
    return Flavor(_FLAVOR[key])


def map_price(raw: str) -> Price:
    return Price(raw.strip().lower())


def map_cuisine(raw: str) -> Cuisine:
    return Cuisine(raw.strip().lower())
