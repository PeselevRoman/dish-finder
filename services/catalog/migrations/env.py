from alembic import context
from dish_common.db import make_engine
from sqlalchemy import text

from app.models import SCHEMA, Base

target = Base.metadata


def run() -> None:
    schema = context.get_x_argument(as_dictionary=True).get("schema", SCHEMA)
    engine = make_engine()
    with engine.connect() as connection:
        connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
        connection = connection.execution_options(schema_translate_map={SCHEMA: schema})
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
