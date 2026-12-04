import subprocess
import sys
import uuid
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from dish_common.db import make_engine
from sqlalchemy import MetaData, inspect, text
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


def _run_cli(schema: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-x", f"schema={schema}", "upgrade", "head"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def migrated_schema() -> Iterator[str]:
    schema = f"t_{uuid.uuid4().hex[:12]}"
    engine = make_engine()
    try:
        result = _run_cli(schema)
        assert result.returncode == 0, result.stderr[-2000:]
        yield schema
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()


def test_alembic_cli_creates_tables(migrated_schema: str) -> None:
    engine = make_engine()
    try:
        names = set(inspect(engine).get_table_names(schema=migrated_schema))
    finally:
        engine.dispose()
    assert {"restaurant", "dish", "dish_tag", "alembic_version"} <= names


def test_migration_matches_models(migrated_schema: str) -> None:
    target = MetaData()
    for table in Base.metadata.sorted_tables:
        table.to_metadata(target, schema=migrated_schema)
    engine = make_engine()
    try:
        with engine.connect() as conn:
            ctx = MigrationContext.configure(
                conn,
                opts={
                    "compare_type": True,
                    "compare_server_default": True,
                    "include_schemas": True,
                    "include_name": lambda name, type_, parent: (
                        name == migrated_schema if type_ == "schema" else True
                    ),
                    "include_object": lambda obj, name, type_, reflected, compare_to: (
                        name != "alembic_version"
                    ),
                },
            )
            diff = compare_metadata(ctx, target)
    finally:
        engine.dispose()
    assert diff == []


def test_env_rejects_bad_schema_name() -> None:
    result = _run_cli('x"; drop schema public; --')
    assert result.returncode != 0
    assert "invalid schema name" in result.stderr


def _run_alembic(schema: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-x", f"schema={schema}", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def test_migration_0002_adds_nullable_column_and_keeps_rows() -> None:
    schema = f"t_{uuid.uuid4().hex[:12]}"
    engine = make_engine()
    try:
        result = _run_alembic(schema, "upgrade", "0001")
        assert result.returncode == 0, result.stderr[-2000:]
        with engine.begin() as conn:
            conn.execute(
                text(
                    f"INSERT INTO \"{schema}\".restaurant (id, name, cuisine) VALUES (1, 'R', 'c')"
                )
            )
            conn.execute(
                text(
                    f'INSERT INTO "{schema}".dish (id, restaurant_id, name, price, photo_url, '
                    "photo_credit) VALUES (1, 1, 'D', 1.00, 'u', 'c'), (2, 1, 'E', 2.00, NULL, NULL)"
                )
            )
        result = _run_alembic(schema, "upgrade", "head")
        assert result.returncode == 0, result.stderr[-2000:]
        columns = {c["name"]: c for c in inspect(engine).get_columns("dish", schema=schema)}
        assert columns["photo_credit_url"]["nullable"] is True
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    f'SELECT id, photo_url, photo_credit, photo_credit_url FROM "{schema}".dish ORDER BY id'
                )
            ).all()
        assert [tuple(r) for r in rows] == [(1, "u", "c", None), (2, None, None, None)]
        result = _run_alembic(schema, "downgrade", "0001")
        assert result.returncode == 0, result.stderr[-2000:]
        names = {c["name"] for c in inspect(engine).get_columns("dish", schema=schema)}
        assert "photo_credit_url" not in names and {"photo_url", "photo_credit"} <= names
        with engine.connect() as conn:
            assert conn.scalar(text(f'SELECT count(*) FROM "{schema}".dish')) == 2
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()


def test_compare_metadata_empty_after_0002(migrated_schema: str) -> None:
    columns = {
        c["name"] for c in inspect(make_engine()).get_columns("dish", schema=migrated_schema)
    }
    assert "photo_credit_url" in columns
    test_migration_matches_models(migrated_schema)
