from pathlib import Path

import pytest

from app.seed.rows import load_raw, sample

from .conftest import make_dish


def test_loader_handles_blank_ingredients_and_padding(tmp_path: Path):
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    path = tmp_path / "m.parquet"
    table = pa.table(
        {
            "dish_id": [1, 2],
            "dish_name": ["  Padded Soup  ", "Plain"],
            "cuisine": [" Italian ", "Thai"],
            "description": [" desc ", None],
            "ingredients": ["  onion ,garlic  ", None],
            "dietary_tags": ["none", ""],
            "spice_level": ["mild", "very hot"],
            "flavor_profile": ["savory", "tangy"],
            "price_range": ["mid", "budget"],
        }
    )
    pq.write_table(table, path)
    rows = load_raw(path)
    assert [r.dish_id for r in rows] == [1, 2]
    assert rows[0].dish_name == "Padded Soup" and rows[0].cuisine == "Italian"
    assert rows[0].ingredients == "onion ,garlic"
    assert rows[1].ingredients == "" and rows[1].description == ""


def test_sample_is_deterministic_and_stratified():
    cuisines = ["Italian", "Thai", "Greek"]
    rows = [make_dish(i, cuisine=cuisines[i % 3]) for i in range(300)]
    a = sample(rows, per_cuisine=50, seed=42)
    b = sample(list(reversed(rows)), per_cuisine=50, seed=42)
    assert a == b
    assert len(a) == 150
    assert [r.dish_id for r in a] == sorted(r.dish_id for r in a)
    for c in cuisines:
        assert sum(r.cuisine == c for r in a) == 50
    assert sample(rows, 50, seed=1) != a
