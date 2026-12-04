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


GUARDED_SCHEMAS = ("catalog", "profile")


def schema_fingerprint(
    engine: Engine, schemas: tuple[str, ...] = GUARDED_SCHEMAS
) -> dict[str, dict[str, list]]:
    """Read-only picture of the real schemas: columns and alembic_version rows per schema.

    A schema that does not exist maps to empty lists, so absent-to-absent compares equal.
    """
    result: dict[str, dict[str, list]] = {}
    with engine.connect() as conn:
        for schema in schemas:
            columns = conn.execute(
                text(
                    "SELECT table_name, column_name, data_type, is_nullable "
                    "FROM information_schema.columns WHERE table_schema = :s "
                    "ORDER BY table_name, ordinal_position"
                ),
                {"s": schema},
            ).all()
            has_version = conn.execute(
                text(
                    "SELECT 1 FROM information_schema.tables "
                    "WHERE table_schema = :s AND table_name = 'alembic_version'"
                ),
                {"s": schema},
            ).first()
            versions = (
                conn.execute(text(f'SELECT version_num FROM "{schema}".alembic_version')).all()
                if has_version
                else []
            )
            result[schema] = {
                "columns": [tuple(r) for r in columns],
                "versions": [tuple(r) for r in versions],
            }
    return result


def describe_fingerprint_diff(before: dict, after: dict) -> str:
    """Empty string when identical, otherwise a readable list of what changed."""
    lines: list[str] = []
    for schema in sorted(set(before) | set(after)):
        for kind in ("columns", "versions"):
            old = set(before.get(schema, {}).get(kind, []))
            new = set(after.get(schema, {}).get(kind, []))
            lines += [f"{schema}.{kind}: added {item}" for item in sorted(new - old)]
            lines += [f"{schema}.{kind}: removed {item}" for item in sorted(old - new)]
    return "\n".join(lines)
