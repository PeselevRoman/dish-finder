import httpx
import pytest
from dish_common.db import session_scope
from dish_common.testing import temp_schema_engine
from dish_common.vocabulary import DishType
from sqlalchemy import MetaData, inspect, select
from sqlalchemy.orm import Session

from app.models import Dish, DishTag, Restaurant
from app.seed import apply_photos
from app.seed import photos as photos_module
from app.seed.apply_photos import apply_pinned_photos, main
from app.seed.photos import Photo

KEY = "SECRET-KEY-123"
PHOTO = Photo("https://img/pizza", "Photo by A on Unsplash", "https://u/a?utm=1")
COLUMNS = [c.key for c in inspect(Dish).column_attrs]
PHOTO_COLUMNS = {"photo_url", "photo_credit", "photo_credit_url"}


class _Provider:
    rate_limited = False
    unauthorized = False

    def __init__(self, photos=None, fail_on=None):
        self.photos = photos if photos is not None else {DishType.pizza: PHOTO}
        self.fail_on = fail_on
        self.asked = []

    def photo_for(self, dish_type):
        self.asked.append(dish_type)
        if dish_type == self.fail_on:
            raise RuntimeError("boom")
        return self.photos.get(dish_type)


@pytest.fixture
def pins(monkeypatch):
    monkeypatch.setattr(photos_module, "PINNED_PHOTOS", {DishType.pizza: "AbCdEf12345"})


@pytest.fixture
def seeded(temp_engine):
    with session_scope(temp_engine) as s:
        s.add(Restaurant(id=1, name="R", cuisine="italian"))
        s.flush()
        for i, kind in enumerate(["pizza", "pizza", "soup", "pasta"], start=1):
            s.add(
                Dish(
                    id=i,
                    restaurant_id=1,
                    name=f"Dish {i}",
                    description=f"d{i}",
                    price=10 + i,
                    embedding=[0.5, 0.25],
                    embedding_model="m",
                    photo_url="old" if kind == "soup" else None,
                    published=bool(i % 2),
                )
            )
        s.flush()
        for i, kind in enumerate(["pizza", "pizza", "soup", "pasta"], start=1):
            s.add_all([DishTag(dish_id=i, group="dish_type", value=kind)])
            s.add(DishTag(dish_id=i, group="cuisine", value="pizza"))  # a decoy value elsewhere
    return temp_engine


def _snapshot(engine):
    with Session(engine) as s:
        rows = s.scalars(select(Dish).order_by(Dish.id)).all()
        return {r.id: {c: getattr(r, c) for c in COLUMNS} for r in rows}


def test_apply_updates_only_photo_columns_of_pinned_types(seeded, pins):
    before = _snapshot(seeded)
    with session_scope(seeded) as s:
        report = apply_pinned_photos(s, _Provider())
    after = _snapshot(seeded)
    assert report.updated == {DishType.pizza: 2}
    for dish_id in (1, 2):
        assert (after[dish_id]["photo_url"], after[dish_id]["photo_credit"]) == (
            PHOTO.url,
            PHOTO.credit,
        )
        assert after[dish_id]["photo_credit_url"] == PHOTO.credit_url
        for col in set(COLUMNS) - PHOTO_COLUMNS:
            assert after[dish_id][col] == before[dish_id][col]
    assert after[3] == before[3] and after[4] == before[4]


def test_apply_skips_a_type_without_a_photo(seeded, pins):
    before = _snapshot(seeded)
    with session_scope(seeded) as s:
        report = apply_pinned_photos(s, _Provider(photos={}))
    assert report.updated == {} and report.skipped == [DishType.pizza]
    assert _snapshot(seeded) == before


def test_apply_only_types_restricts_the_run(seeded, monkeypatch):
    monkeypatch.setattr(
        photos_module,
        "PINNED_PHOTOS",
        {DishType.pizza: "AbCdEf12345", DishType.soup: "ZzZzZz12345"},
    )
    provider = _Provider(photos={DishType.pizza: PHOTO, DishType.soup: PHOTO})
    with session_scope(seeded) as s:
        report = apply_pinned_photos(s, provider, only_types=[DishType.soup])
    assert report.updated == {DishType.soup: 1} and provider.asked == [DishType.soup]


def test_apply_is_one_transaction_and_rolls_back_on_error(seeded, monkeypatch):
    monkeypatch.setattr(
        photos_module,
        "PINNED_PHOTOS",
        {DishType.pizza: "AbCdEf12345", DishType.soup: "ZzZzZz12345"},
    )
    before = _snapshot(seeded)
    provider = _Provider(
        photos={DishType.pizza: PHOTO, DishType.soup: PHOTO}, fail_on=DishType.soup
    )
    with pytest.raises(RuntimeError), session_scope(seeded) as s:
        apply_pinned_photos(s, provider)
    assert DishType.pizza in provider.asked
    assert _snapshot(seeded) == before


def test_apply_without_pins_reports_nothing_to_do(seeded, monkeypatch, capsys):
    monkeypatch.setattr(photos_module, "PINNED_PHOTOS", {})
    before = _snapshot(seeded)
    provider = _Provider()
    with session_scope(seeded) as s:
        report = apply_pinned_photos(s, provider)
    assert report.updated == {} and provider.asked == []
    monkeypatch.delenv("UNSPLASH_ACCESS_KEY", raising=False)
    assert main([], engine_factory=lambda: seeded) == 0
    assert "no pinned photos configured" in capsys.readouterr().out
    assert _snapshot(seeded) == before


def test_apply_dry_run_makes_no_request_and_no_write(seeded, pins, monkeypatch, capsys):
    monkeypatch.setenv("UNSPLASH_ACCESS_KEY", KEY)

    def no_http(*a, **k):
        raise AssertionError("dry run must not build a provider")

    monkeypatch.setattr(apply_photos, "UnsplashProvider", no_http)
    monkeypatch.setattr(httpx.Client, "send", no_http)
    before = _snapshot(seeded)
    code = main(
        ["--dry-run"],
        engine_factory=lambda: seeded,
        photo_provider_factory=lambda: no_http(),
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "pizza" in out and "2 dishes" in out and "dry run" in out
    assert KEY not in out
    assert _snapshot(seeded) == before


def test_apply_cli_updates_and_reports_counts(seeded, pins, capsys):
    code = main([], engine_factory=lambda: seeded, photo_provider_factory=lambda: _Provider())
    assert code == 0
    assert "pizza: 2 dishes" in capsys.readouterr().out
    assert _snapshot(seeded)[1]["photo_url"] == PHOTO.url


def test_apply_cli_with_a_refused_provider_changes_nothing(seeded, pins, capsys):
    before = _snapshot(seeded)
    code = main([], engine_factory=lambda: seeded, photo_provider_factory=lambda: _Provider({}))
    assert code == 0
    assert "no photo" in capsys.readouterr().out
    assert _snapshot(seeded) == before


def test_apply_cli_exits_2_when_database_not_migrated_or_key_missing(
    pins, monkeypatch, capsys, temp_engine
):
    monkeypatch.setenv("UNSPLASH_ACCESS_KEY", KEY)
    with temp_schema_engine("catalog", MetaData()) as bare:
        assert main([], engine_factory=lambda: bare) == 2
    err = capsys.readouterr().err
    assert "alembic upgrade head" in err and len(err.strip().splitlines()) == 1
    assert KEY not in err

    monkeypatch.delenv("UNSPLASH_ACCESS_KEY")
    assert main([], engine_factory=lambda: temp_engine) == 2
    err = capsys.readouterr().err
    assert "UNSPLASH_ACCESS_KEY" in err and len(err.strip().splitlines()) == 1
    assert "Traceback" not in err


def test_apply_cli_missing_database_url_is_a_clean_error(pins, monkeypatch, capsys):
    monkeypatch.setenv("UNSPLASH_ACCESS_KEY", KEY)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert main([]) == 2
    err = capsys.readouterr().err
    assert err.startswith("error:") and len(err.strip().splitlines()) == 1
