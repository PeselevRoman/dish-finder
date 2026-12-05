import re

from alembic import context
from dish_common.db import make_engine
from sqlalchemy import text

from app.models import SCHEMA, Base
from migrations._schema import guard_real_schema

target = Base.metadata


def run() -> None:
    schema = context.get_x_argument(as_dictionary=True).get("schema", SCHEMA)
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", schema):
        raise ValueError(f"invalid schema name for -x schema=: {schema!r}")
    engine = make_engine()
    with engine.connect() as connection:
        connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
        connection = connection.execution_options(schema_translate_map={SCHEMA: schema})
        if schema != SCHEMA:
            # NOTE: alembic ALTER-style ops ignore schema_translate_map; revisions must use
            # migrations._schema.current_schema() for them. This guard fails fast if one forgets.
            guard_real_schema(connection)
        context.configure(
            connection=connection,
            target_metadata=target,
            version_table_schema=schema,
            include_schemas=False,
        )
        with context.begin_transaction():
            context.run_migrations()
        connection.commit()
    engine.dispose()


run()
