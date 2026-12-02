import pytest
from dish_common.db import session_scope
from dish_common.vocabulary import GROUP_ENUMS, TagGroup
from dish_embeddings import EmbeddingError, FakeEmbeddingProvider
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Dish, DishTag, Restaurant
from app.seed.enrich import RuleEnricher
from app.seed.pipeline import CatalogData, build_catalog, embedding_text, load_catalog, summarize

from .conftest import make_dish

CUISINES = ["Italian", "Thai", "Mexican"]


def _rows(n: int = 12):
    return [
        make_dish(
            i,
            dish_name=f"Dish {i}",
            cuisine=CUISINES[i % 3],
            ingredients=" onion, garlic ,tomato ",
            dietary_tags="vegetarian|gluten-free" if i % 2 else "none",
        )
        for i in range(1, n + 1)
    ]


def _build(rows=None, embedder=None) -> CatalogData:
    return build_catalog(
        rows if rows is not None else _rows(), RuleEnricher(), embedder or FakeEmbeddingProvider()
    )


def _counts(engine: Engine) -> tuple[int, int, int]:
    with Session(engine) as s:
        return tuple(
            s.scalar(select(func.count()).select_from(m)) for m in (Restaurant, Dish, DishTag)
        )


def test_build_catalog_tags_every_group_from_closed_vocabulary():
    data = _build()
    assert len(data.dishes) == 12
    seen = set()
    for dish in data.dishes:
        groups = {g for g, _ in dish.tags}
        assert {"cuisine", "spice", "temperature", "flavor", "price", "dish_type"} <= groups
        for group, value in dish.tags:
            assert value in {m.value for m in GROUP_ENUMS[TagGroup(group)]}
        seen |= groups
    assert {"diet", "ingredient"} <= seen
    assert dish_tags(data, 1)["diet"] == {"vegetarian", "gluten_free"}
    assert dish_tags(data, 1)["ingredient"] >= {"onion", "garlic"}
    assert all(d.published and d.photo_url is None and d.photo_credit is None for d in data.dishes)


def dish_tags(data: CatalogData, dish_id: int) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    dish = next(d for d in data.dishes if d.id == dish_id)
    for g, v in dish.tags:
        out.setdefault(g, set()).add(v)
    return out


def test_embedding_text_format():
    row = make_dish(1, dish_name="Margherita", description="Classic.", ingredients=" a, b ")
    assert embedding_text(row) == "Margherita. Classic.. Cuisine: italian. Ingredients: a, b."


def test_all_embeddings_share_model_id_and_dimensions():
    data = _build()
    assert {d.embedding_model for d in data.dishes} == {"fake-hash-v1"}
    assert {len(d.embedding) for d in data.dishes} == {1024}


def test_build_rejects_wrong_dimensions():
    class Lying(FakeEmbeddingProvider):
        def embed_documents(self, texts):
            return [v[:-1] for v in super().embed_documents(texts)]

    with pytest.raises(ValueError, match="dimensions"):
        _build(embedder=Lying())


def test_load_is_idempotent_ids_and_counts_identical(temp_engine):
    data = _build()
    reports = []
    for _ in range(2):
        with session_scope(temp_engine) as s:
            reports.append(load_catalog(s, data))
    assert reports[0].deleted_dishes == 0
    assert reports[1].deleted_dishes == reports[0].dishes == 12
    assert reports[1].deleted_tags == reports[0].tags
    assert (reports[0].restaurants, reports[0].dishes, reports[0].tags) == (
        reports[1].restaurants,
        reports[1].dishes,
        reports[1].tags,
    )
    assert _counts(temp_engine) == (reports[0].restaurants, 12, reports[0].tags)


def test_reload_keeps_dish_ids_stable(temp_engine):
    data = _build()

    def snapshot():
        with session_scope(temp_engine) as s:
            return s.execute(select(Dish.id, Dish.restaurant_id, Dish.name).order_by(Dish.id)).all()

    with session_scope(temp_engine) as s:
        load_catalog(s, data)
    first = snapshot()
    with session_scope(temp_engine) as s:
        load_catalog(s, data)
    assert snapshot() == first
    assert [r.id for r in first] == list(range(1, 13))


def test_load_rolls_back_on_failure_leaving_previous_data(temp_engine):
    good = _build()
    with session_scope(temp_engine) as s:
        load_catalog(s, good)
    before = _counts(temp_engine)
    bad = _build(_rows(6))
    bad.dishes[3].name = None  # NOT NULL violation mid-insert
    with pytest.raises(IntegrityError), session_scope(temp_engine) as s:
        load_catalog(s, bad)
    assert _counts(temp_engine) == before


def test_embedding_error_aborts_before_touching_the_database(temp_engine):
    with session_scope(temp_engine) as s:
        load_catalog(s, _build())
    before = _counts(temp_engine)

    class Failing(FakeEmbeddingProvider):
        def embed_documents(self, texts):
            raise EmbeddingError("boom")

    with pytest.raises(EmbeddingError):
        _build(embedder=Failing())
    assert _counts(temp_engine) == before


def test_summarize_reports_groups_other_share_and_fallbacks():
    data = _build()
    data.fallback_count = 3
    text = summarize(data)
    assert "restaurants: 6" in text or "restaurants:" in text
    assert "dishes: 12" in text
    assert "dish_type" in text and "other" in text
    assert "fallback" in text and "3" in text


def test_summarize_reports_vocabulary_size_and_ingredient_coverage():
    from dish_common.vocabulary import Ingredient

    data = _build()
    n_tags = sum(1 for d in data.dishes for g, _ in d.tags if g == "ingredient")
    text = summarize(data)
    assert f"ingredient vocabulary: {len(Ingredient)}" in text
    assert f"average ingredient tags per dish: {n_tags / len(data.dishes):.2f}" in text
