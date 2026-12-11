import pytest

from dish_common.db import database_url, make_engine


@pytest.mark.parametrize(
    "raw",
    [
        "postgresql://u:p@localhost:5432/d",
        "postgres://u:p@localhost:5432/d",
        "postgresql+psycopg://u:p@localhost:5432/d",
    ],
)
def test_make_engine_normalizes_scheme(raw: str) -> None:
    engine = make_engine(raw)
    assert engine.url.drivername == "postgresql+psycopg"
    assert engine.url.host == "localhost"
    engine.dispose()


def test_database_url_unset_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        database_url()


def test_make_engine_sets_a_connect_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    """A stopped RDS drops packets; without a timeout a request would hang for about 2 minutes."""
    seen: dict = {}

    def fake_create_engine(url, **kwargs):
        seen.update(kwargs)
        return object()

    monkeypatch.setattr("dish_common.db.create_engine", fake_create_engine)
    make_engine("postgresql://u:p@localhost:5432/d")
    assert seen["connect_args"]["connect_timeout"] <= 10
