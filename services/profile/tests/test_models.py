import subprocess
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from dish_common.db import make_engine
from sqlalchemy import MetaData, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import HardPref, Preferable

ROOT = Path(__file__).resolve().parent.parent


def test_hard_pref_unique_per_user_type_value(temp_engine: Engine) -> None:
    with Session(temp_engine) as session:
        session.add(HardPref(user_id=1, type="banned_dish", value="1", source="settings"))
        session.commit()
        session.add(HardPref(user_id=1, type="banned_dish", value="1", source="feedback"))
        with pytest.raises(IntegrityError):
            session.commit()


def test_preferable_unique_per_user_type_value(temp_engine: Engine) -> None:
    with Session(temp_engine) as session:
        session.add(Preferable(user_id=1, type="dish", value="1", weight=1.0))
        session.commit()
        session.add(Preferable(user_id=1, type="dish", value="1", weight=2.0))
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


def test_alembic_cli_creates_tables_and_demo_user(migrated_schema: str) -> None:
    engine = make_engine()
    try:
        names = set(inspect(engine).get_table_names(schema=migrated_schema))
        with engine.connect() as conn:
            ids = (
                conn.execute(text(f'SELECT id FROM "{migrated_schema}".demo_user')).scalars().all()
            )
    finally:
        engine.dispose()
    assert {"demo_user", "hard_pref", "preferable", "order", "alembic_version"} <= names
    assert list(ids) == [1]


def test_migration_matches_models(migrated_schema: str) -> None:
    from app.models import Base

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
