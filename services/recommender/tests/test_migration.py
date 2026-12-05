import re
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
REAL = ("catalog", "profile", "recommender")


def _alembic(args: list[str], ini: Path | None = None):
    cmd = [sys.executable, "-m", "alembic"]
    if ini is not None:
        cmd += ["-c", str(ini)]
    return subprocess.run(cmd + args, cwd=ROOT, capture_output=True, text=True, check=False)


@pytest.fixture
def temp_name():
    schema = f"t_{uuid.uuid4().hex[:12]}"
    yield schema
    engine = make_engine()
    try:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
    finally:
        engine.dispose()


def test_upgrade_creates_both_tables_in_the_temp_schema_only(temp_name):
    engine = make_engine()
    try:
        before = schema_fingerprint(engine, REAL)
        result = _alembic(["-x", f"schema={temp_name}", "upgrade", "head"])
        assert result.returncode == 0, result.stderr
        with engine.connect() as conn:
            tables = {
                r[0]
                for r in conn.execute(
                    text(
                        "SELECT table_name FROM information_schema.tables WHERE table_schema = :s"
                    ),
                    {"s": temp_name},
                )
            }
        assert {"session", "session_event", "alembic_version"} <= tables
        assert schema_fingerprint(engine, REAL) == before
    finally:
        engine.dispose()


def test_revision_0001_uses_only_create_table():
    source = (ROOT / "migrations" / "versions" / "0001_init.py").read_text()
    ops = set(re.findall(r"op\.(\w+)\(", source))
    assert ops == {"create_table", "drop_table"}


@pytest.mark.parametrize(
    "statement",
    [
        "ALTER TABLE recommender.session ADD COLUMN x TEXT",
        'ALTER TABLE "recommender"."session" ADD COLUMN x TEXT',
        "INSERT INTO RECOMMENDER.session (id) VALUES (1)",
    ],
)
def test_matcher_flags_statements_naming_the_real_schema(statement):
    assert references_real_schema(statement)


@pytest.mark.parametrize(
    "statement",
    [
        "ALTER TABLE t_ab12cd34ef56.session ADD COLUMN x TEXT",
        "SELECT * FROM t_x.recommender_x",
        "SELECT 'see recommender.session' AS note",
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
    op.add_column("guard_probe_nonexistent", sa.Column("x", sa.Text()), schema="recommender")


def downgrade():
    pass
'''


def test_guard_blocks_a_revision_that_targets_the_real_schema(tmp_path, temp_name):
    scripts = tmp_path / "migrations"
    (scripts / "versions").mkdir(parents=True)
    shutil.copy(ROOT / "migrations" / "env.py", scripts / "env.py")
    shutil.copy(ROOT / "migrations" / "versions" / "0001_init.py", scripts / "versions")
    (scripts / "versions" / "0099_evil.py").write_text(EVIL)
    ini = tmp_path / "alembic.ini"
    ini.write_text(f"[alembic]\nscript_location = {scripts}\nprepend_sys_path = {ROOT}\n")
    engine = make_engine()
    try:
        before = schema_fingerprint(engine, REAL)
        result = _alembic(["-x", f"schema={temp_name}", "upgrade", "head"], ini)
        assert result.returncode != 0
        assert "migration refused" in result.stderr
        assert "real 'recommender' schema" in result.stderr
        assert schema_fingerprint(engine, REAL) == before
    finally:
        engine.dispose()
