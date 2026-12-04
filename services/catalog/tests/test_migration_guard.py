import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from dish_common.db import make_engine
from dish_common.testing import schema_fingerprint
from sqlalchemy import text

from migrations._schema import references_real_schema

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    "statement",
    [
        "ALTER TABLE catalog.dish ADD COLUMN x TEXT",
        'ALTER TABLE "catalog"."dish" ADD COLUMN x TEXT',
        "alter table CATALOG.dish drop column x",
        "INSERT INTO catalog.dish (id) VALUES (1)",
        "SELECT * FROM dish d JOIN catalog.restaurant r ON r.id = d.restaurant_id",
        "CREATE INDEX ix ON catalog . dish (name)",
        "DROP TABLE (catalog.dish)",
        "UPDATE\ncatalog.dish SET name = 'x'",
    ],
)
def test_matcher_flags_statements_naming_the_real_schema(statement):
    assert references_real_schema(statement)


@pytest.mark.parametrize(
    "statement",
    [
        "ALTER TABLE t_ab12cd34ef56.dish ADD COLUMN photo_credit_url TEXT",
        'ALTER TABLE "t_ab12cd34ef56"."dish" DROP COLUMN photo_credit_url',
        "CREATE TABLE t_x.dish (id SERIAL NOT NULL, PRIMARY KEY (id))",
        "INSERT INTO t_x.alembic_version (version_num) VALUES ('0002')",
        "SELECT version_num FROM t_x.alembic_version",
        "ALTER TABLE mycatalog.dish ADD COLUMN x TEXT",
        'ALTER TABLE "mycatalog"."dish" ADD COLUMN x TEXT',
        "SELECT * FROM t_x.catalog_x",
        "SELECT * FROM t_x.catalog",
        "SELECT * FROM pg_catalog.pg_class",
        "SELECT name FROM t_x.dish WHERE description = 'see catalog.dish for details'",
        "SELECT catalog FROM t_x.dish",
        "SELECT 1 AS catalog",
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'catalog'",
        "SELECT 'it''s the catalog.' AS note",
    ],
)
def test_matcher_has_no_false_positives(statement):
    assert not references_real_schema(statement)


EVIL = '''"""deliberately targets the real schema"""
import sqlalchemy as sa
from alembic import op

revision = "0099"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    # table does not exist, so even a failing guard could not alter anything real
    op.add_column("guard_probe_nonexistent", sa.Column("x", sa.Text()), schema="catalog")


def downgrade():
    pass
'''


def test_guard_blocks_a_revision_that_targets_the_real_schema(tmp_path):
    scripts = tmp_path / "migrations"
    (scripts / "versions").mkdir(parents=True)
    shutil.copy(ROOT / "migrations" / "env.py", scripts / "env.py")
    shutil.copy(ROOT / "migrations" / "versions" / "0001_init.py", scripts / "versions")
    (scripts / "versions" / "0099_evil.py").write_text(EVIL)
    ini = tmp_path / "alembic.ini"
    ini.write_text(f"[alembic]\nscript_location = {scripts}\nprepend_sys_path = {ROOT}\n")
    schema = f"t_{uuid.uuid4().hex[:12]}"
    engine = make_engine()
    try:
        before = schema_fingerprint(engine)
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "alembic",
                "-c",
                str(ini),
                "-x",
                f"schema={schema}",
                "upgrade",
                "head",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode != 0
        assert "migration refused" in result.stderr
        assert "real 'catalog' schema" in result.stderr
        assert schema_fingerprint(engine) == before
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()
