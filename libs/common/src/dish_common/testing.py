"""Test helpers: throwaway schema isolation on a shared database."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, MetaData, text

from dish_common.db import make_engine


@contextmanager
def temp_schema_engine(logical_schema: str, metadata: MetaData) -> Iterator[Engine]:
    temp = f"t_{uuid.uuid4().hex[:12]}"
    base = make_engine()
    try:
        with base.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA "{temp}"'))
        engine = base.execution_options(schema_translate_map={logical_schema: temp})
        metadata.create_all(engine)
        yield engine
    finally:
        with base.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{temp}" CASCADE'))
        base.dispose()
