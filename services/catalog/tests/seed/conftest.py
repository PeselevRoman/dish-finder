import json
from pathlib import Path

import pytest

from app.seed.rows import RawDish

FIXTURE = Path(__file__).parent / "fixtures" / "dishes.json"


def make_dish(dish_id: int = 1, **kw) -> RawDish:
    base = {
        "dish_id": dish_id,
        "dish_name": "Test Dish",
        "cuisine": "Italian",
        "description": "A test dish.",
        "ingredients": "onion, garlic",
        "dietary_tags": "none",
        "spice_level": "mild",
        "flavor_profile": "savory",
        "price_range": "mid",
    }
    base.update(kw)
    return RawDish(**base)


@pytest.fixture
def labeled():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return [
        (RawDish(**{k: v for k, v in row.items() if k != "expected"}), row["expected"])
        for row in data
    ]
