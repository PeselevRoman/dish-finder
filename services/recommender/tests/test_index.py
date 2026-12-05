import numpy as np
import pytest

from app.index import CatalogIndex
from tests.helpers import make_snapshot


def _snap():
    return make_snapshot(
        [
            {"id": 7, "restaurant_id": 1, "embedding": [3.0, 4.0], "tags": {"diet": ["vegan"]}},
            {
                "id": 2,
                "restaurant_id": 2,
                "embedding": [0.0, 0.0],
                "tags": {"diet": ["vegan", "kosher"], "spice": ["hot"]},
                "price": 9.5,
            },
            {"id": 5, "restaurant_id": 1, "embedding": [1.0, 0.0]},
        ]
    )


def test_from_snapshot_shapes_and_normalization():
    idx = CatalogIndex.from_snapshot(_snap())
    assert idx.size == 3
    assert idx.version == "v1"
    assert idx.embedding_model == "test-model"
    assert idx.dimensions == 2
    assert idx.dish_ids.dtype == np.int64
    assert idx.dish_ids.tolist() == [2, 5, 7]
    assert idx.restaurant_ids.dtype == np.int64
    assert idx.restaurant_ids.tolist() == [2, 1, 1]
    assert idx.embeddings.dtype == np.float32
    assert idx.embeddings.shape == (3, 2)
    assert idx.embeddings[idx.row_of(2)].tolist() == [0.0, 0.0]
    np.testing.assert_allclose(idx.embeddings[idx.row_of(7)], [0.6, 0.8], rtol=1e-6)
    assert idx.row_of(999) is None
    assert idx.meta[2].price == 9.5
    assert idx.meta[7].restaurant_name == "restaurant 1"


def test_tag_matrix_marks_exactly_the_dish_tags():
    idx = CatalogIndex.from_snapshot(_snap())
    assert idx.tags.dtype == bool
    assert idx.tags.shape == (3, 3)
    assert set(idx.tag_columns) == {"diet:vegan", "diet:kosher", "spice:hot"}
    vegan = idx.tag_column("diet:vegan")
    assert idx.tags[:, vegan].tolist() == [True, False, True]
    assert idx.tags[idx.row_of(2), idx.tag_column("diet:kosher")]
    assert not idx.tags[idx.row_of(7), idx.tag_column("diet:kosher")]
    assert idx.tags[idx.row_of(5)].sum() == 0


def test_unknown_tag_has_no_column():
    idx = CatalogIndex.from_snapshot(_snap())
    assert idx.tag_column("diet:gluten-free") is None


def test_empty_snapshot_builds_an_empty_index():
    idx = CatalogIndex.from_snapshot(make_snapshot([]))
    assert idx.size == 0
    assert idx.dimensions is None
    assert idx.embeddings.shape == (0, 0)
    assert idx.tags.shape == (0, 0)


def test_malformed_snapshot_raises_value_error():
    bad = _snap()
    del bad["dishes"][0]["name"]
    with pytest.raises(ValueError):
        CatalogIndex.from_snapshot(bad)
    ragged = _snap()
    ragged["dishes"][1]["embedding"] = [1.0, 2.0, 3.0]
    with pytest.raises(ValueError):
        CatalogIndex.from_snapshot(ragged)


def test_bare_value_has_no_column():
    idx = CatalogIndex.from_snapshot(_snap())
    assert idx.tag_column("vegan") is None


def test_same_value_in_two_groups_gets_two_columns():
    snap = make_snapshot(
        [
            {"id": 1, "restaurant_id": 1, "embedding": [1.0], "tags": {"a": ["x"]}},
            {"id": 2, "restaurant_id": 1, "embedding": [1.0], "tags": {"b": ["x"]}},
        ]
    )
    idx = CatalogIndex.from_snapshot(snap)
    assert idx.tag_column("a:x") != idx.tag_column("b:x")
    assert idx.tags.shape == (2, 2)
    assert idx.tags[idx.row_of(1), idx.tag_column("a:x")]
    assert not idx.tags[idx.row_of(1), idx.tag_column("b:x")]


def test_duplicate_dish_ids_raise_value_error():
    snap = make_snapshot(
        [
            {"id": 1, "restaurant_id": 1, "embedding": [1.0]},
            {"id": 1, "restaurant_id": 1, "embedding": [1.0]},
        ]
    )
    with pytest.raises(ValueError, match="duplicate"):
        CatalogIndex.from_snapshot(snap)


def test_dishes_with_null_dimensions_raise_value_error():
    snap = _snap()
    snap["dimensions"] = None
    with pytest.raises(ValueError, match="dimensions"):
        CatalogIndex.from_snapshot(snap)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_embedding_value_raises_value_error(bad):
    dishes = [{"id": 1, "restaurant_id": 1, "embedding": [1.0, bad]}]
    with pytest.raises(ValueError, match="non-finite"):
        CatalogIndex.from_snapshot(make_snapshot(dishes))
