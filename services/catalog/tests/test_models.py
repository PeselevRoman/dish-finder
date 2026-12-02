import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from dish_common.db import make_engine
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Base, Dish, DishTag, Restaurant

ROOT = Path(__file__).resolve().parent.parent


def test_dish_roundtrip_keeps_embedding_and_price(temp_engine: Engine) -> None:
    embedding = [0.25, -0.5, 1.0]
    with Session(temp_engine) as session:
        restaurant = Restaurant(name="Trattoria", cuisine="italian", active=True)
        session.add(restaurant)
        session.flush()
        restaurant_id = restaurant.id
        dish = Dish(
            restaurant_id=restaurant_id,
            name="Carbonara",
            description="Pasta",
            price=Decimal("12.50"),
            embedding=embedding,
            embedding_model="fake",
            published=True,
        )
        session.add(dish)
        session.commit()
        dish_id = dish.id
    with Session(temp_engine) as session:
        loaded = session.get(Dish, dish_id)
        assert loaded is not None
        assert loaded.price == Decimal("12.50")
        assert loaded.embedding == embedding
        assert loaded.restaurant_id == restaurant_id


def test_dish_tag_primary_key_rejects_duplicates(temp_engine: Engine) -> None:
    with Session(temp_engine) as session:
        restaurant = Restaurant(name="R", cuisine="c", active=True)
        session.add(restaurant)
        session.flush()
        dish = Dish(restaurant_id=restaurant.id, name="D", price=Decimal("1.00"), published=True)
        session.add(dish)
        session.flush()
        session.add(DishTag(dish_id=dish.id, group="diet", value="vegan"))
        session.commit()
        session.add(DishTag(dish_id=dish.id, group="diet", value="vegan"))
        with pytest.raises(IntegrityError):
            session.commit()


def test_migration_matches_models() -> None:
    schema = f"t_{uuid.uuid4().hex[:12]}"
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.cmd_opts = type("Opts", (), {"x": [f"schema={schema}"]})()
    engine = make_engine()
    try:
        command.upgrade(cfg, "head")
        inspector = inspect(engine)
        assert set(inspector.get_table_names(schema=schema)) >= {
            "restaurant",
            "dish",
            "dish_tag",
        }
        for table in Base.metadata.sorted_tables:
            actual = {c["name"] for c in inspector.get_columns(table.name, schema=schema)}
            assert actual == {c.name for c in table.columns}
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()
