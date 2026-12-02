"""Raw MenuVision rows: loading and deterministic stratified sampling."""

import random
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RawDish:
    dish_id: int
    dish_name: str
    cuisine: str
    description: str
    ingredients: str  # comma-separated
    dietary_tags: str  # pipe-separated
    spice_level: str
    flavor_profile: str
    price_range: str


def _text(value: object) -> str:
    return "" if value is None else str(value).strip()


def load_raw(path: Path) -> list[RawDish]:
    import pyarrow.parquet as pq

    table = pq.read_table(path)
    return [
        RawDish(
            dish_id=int(r["dish_id"]),
            dish_name=_text(r["dish_name"]),
            cuisine=_text(r["cuisine"]),
            description=_text(r["description"]),
            ingredients=_text(r["ingredients"]),
            dietary_tags=_text(r["dietary_tags"]),
            spice_level=_text(r["spice_level"]),
            flavor_profile=_text(r["flavor_profile"]),
            price_range=_text(r["price_range"]),
        )
        for r in table.to_pylist()
    ]


def sample(rows: list[RawDish], per_cuisine: int = 50, seed: int = 42) -> list[RawDish]:
    """Up to `per_cuisine` rows per cuisine; independent of input order; sorted by dish_id."""
    by_cuisine: dict[str, list[RawDish]] = {}
    for row in sorted(rows, key=lambda r: r.dish_id):
        by_cuisine.setdefault(row.cuisine, []).append(row)
    picked: list[RawDish] = []
    for cuisine in sorted(by_cuisine):
        group = by_cuisine[cuisine]
        rng = random.Random(f"{seed}:{cuisine}")
        picked.extend(group if len(group) <= per_cuisine else rng.sample(group, per_cuisine))
    return sorted(picked, key=lambda r: r.dish_id)
