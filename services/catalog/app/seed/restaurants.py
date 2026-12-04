"""Fictional restaurants per cuisine and balanced dish assignment."""

from dataclasses import dataclass

from dish_common.vocabulary import Cuisine

from app.seed.mapping import map_cuisine
from app.seed.rows import RawDish

# The ten largest MenuVision cuisines by row count get 3 restaurants each, the rest 2:
# Mexican 655, Indian 642, Chinese 625, Israeli 605, Thai 602, American 570, Persian 563,
# Turkish 508, Italian 503, Georgian 497 (the next, Peruvian, is smaller).
TOP_CUISINES = frozenset(
    [
        "mexican",
        "indian",
        "chinese",
        "israeli",
        "thai",
        "american",
        "persian",
        "turkish",
        "italian",
        "georgian",
    ]
)

_NAMES: dict[str, list[str]] = {
    "mexican": ["Casa Maiz", "El Fogon Azul", "Taqueria Sol"],
    "indian": ["Masala Garden", "Saffron Table", "Tandoor House"],
    "chinese": ["Golden Wok", "Jade Lantern", "Dragon Pearl Kitchen"],
    "israeli": ["Shuk Kitchen", "Hummus Bayit", "Tel Aviv Table"],
    "thai": ["Basil and Lime", "Lemongrass Corner", "Bangkok Street"],
    "american": ["Maple Street Grill", "Stars and Skillet", "The Corner Diner"],
    "persian": ["Saffron Garden", "Shiraz Kitchen", "Pomegranate House"],
    "turkish": ["Bosphorus Grill", "Anatolia Table", "Istanbul Meze"],
    "italian": ["Trattoria Luna", "Nonna's Table", "Osteria Verde"],
    "georgian": ["Tbilisi Hearth", "Khachapuri House", "Caucasus Table"],
    "peruvian": ["Inca Cevicheria", "Lima Kitchen"],
    "ethiopian": ["Injera House", "Addis Table"],
    "japanese": ["Sakura Izakaya", "Kyoto Counter"],
    "greek": ["Olive and Sea", "Athena Taverna"],
    "lebanese": ["Cedar Kitchen", "Beirut Mezze"],
    "spanish": ["La Tapa Roja", "Barcelona Bites"],
    "korean": ["Seoul Table", "Kimchi House"],
    "french": ["Petit Bistro", "Maison Lumiere"],
    "vietnamese": ["Pho Saigon", "Lotus Noodle Bar"],
    "moroccan": ["Marrakech Riad", "Tagine Corner"],
}


@dataclass(frozen=True)
class RestaurantSpec:
    id: int
    name: str
    cuisine: Cuisine


def build_restaurants(cuisines: list[Cuisine]) -> list[RestaurantSpec]:
    """Specs for the given cuisines (repeats ignored), ids 1..N in Cuisine enum order."""
    try:
        wanted = {Cuisine(c) for c in cuisines}
    except ValueError as exc:
        raise ValueError(f"unknown cuisine: {exc}") from exc
    specs: list[RestaurantSpec] = []
    for cuisine in Cuisine:
        if cuisine not in wanted:
            continue
        count = 3 if cuisine.value in TOP_CUISINES else 2
        for name in _NAMES[cuisine.value][:count]:
            specs.append(RestaurantSpec(len(specs) + 1, name, cuisine))
    return specs


def assign(dishes: list[RawDish], restaurants: list[RestaurantSpec]) -> dict[int, int]:
    """dish_id -> restaurant id, round-robin by dish_id within each cuisine."""
    by_cuisine: dict[Cuisine, list[RestaurantSpec]] = {}
    for spec in restaurants:
        by_cuisine.setdefault(spec.cuisine, []).append(spec)
    counters: dict[Cuisine, int] = {}
    out: dict[int, int] = {}
    for dish in sorted(dishes, key=lambda d: d.dish_id):
        try:
            cuisine = map_cuisine(dish.cuisine)
        except ValueError as exc:
            raise ValueError(f"dish {dish.dish_id}: unknown cuisine {dish.cuisine!r}") from exc
        options = by_cuisine.get(cuisine)
        if not options:
            raise ValueError(f"dish {dish.dish_id}: no restaurant for cuisine {cuisine.value!r}")
        i = counters.get(cuisine, 0)
        out[dish.dish_id] = options[i % len(options)].id
        counters[cuisine] = i + 1
    return out
