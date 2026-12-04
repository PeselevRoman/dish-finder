"""Schema helpers shared by env.py and the revisions.

Alembic ALTER-style operations (add_column, drop_column, alter_column, create_index, execute with
literal table names, ...) IGNORE the ``schema_translate_map`` that env.py sets for ``-x schema=``:
they would hit the real ``profile`` schema. Only ``create_table``/``drop_table`` are translated.
So EVERY non-create_table operation in a revision must pass ``schema=current_schema()``.

As a safety net, env.py installs ``guard_real_schema`` whenever the target schema is not the
default one: any statement that names the real schema is refused before it is sent.
"""

import re

from alembic import op
from sqlalchemy import event
from sqlalchemy.engine import Connection

DEFAULT_SCHEMA = "profile"

_LITERAL = re.compile(r"'(?:[^']|'')*'")
_REAL = re.compile(rf'(?<![\w$.])(?:{DEFAULT_SCHEMA}|"{DEFAULT_SCHEMA}")\s*\.', re.IGNORECASE)


def current_schema() -> str:
    """The schema this migration run targets (translated name, default ``profile``)."""
    translate = op.get_bind().get_execution_options().get("schema_translate_map") or {}
    return translate.get(DEFAULT_SCHEMA, DEFAULT_SCHEMA)


def references_real_schema(statement: str) -> bool:
    """True when the SQL uses ``profile.`` or ``"profile".`` as a schema qualifier.

    String literals are ignored; longer identifiers (``myprofile.``, ``t_x.profile_x``,
    ``pg_profile.``) do not match.
    """
    return _REAL.search(_LITERAL.sub("''", statement)) is not None


def guard_real_schema(connection: Connection) -> None:
    @event.listens_for(connection, "before_cursor_execute")
    def _refuse(conn, cursor, statement, parameters, context, executemany):
        if references_real_schema(statement):
            raise RuntimeError(
                f"migration refused: statement targets the real {DEFAULT_SCHEMA!r} schema while "
                "running with -x schema=<other>; pass schema=current_schema() to this operation"
            )
