import httpx
from dish_common.db import session_scope
from dish_common.testing import temp_schema_engine
from dish_common.vocabulary import Cuisine, DishType
from sqlalchemy import MetaData, select
from sqlalchemy.orm import Session

from app.models import CuisinePhoto
from app.seed import photos as photos_module
from app.seed.apply_cuisine_photos import apply_cuisine_photos, main
from app.seed.photos import CUISINE_SEARCH_TERMS, UnsplashProvider

KEY = "SECRET-KEY-123"
ALL = list(Cuisine)


class Stub:
    """Stubbed Unsplash API: counts search calls, can rate limit after N searches."""

    def __init__(self, limit_after=None, fail_for=()):
        self.limit_after = limit_after
        self.fail_for = fail_for
        self.searches: list[str] = []
        self.paths: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.paths.append(request.url.path)
        if request.url.path == "/search/photos":
            query = request.url.params["query"]
            if self.limit_after is not None and len(self.searches) >= self.limit_after:
                return httpx.Response(429)
            self.searches.append(query)
            if any(f in query for f in self.fail_for):
                return httpx.Response(200, json={"results": []})
            slug = query.replace(" ", "-")
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "urls": {"regular": f"https://images.unsplash.com/{slug}"},
                            "user": {"name": "Ann", "links": {"html": "https://unsplash.com/@ann"}},
                            "links": {"download_location": f"https://api.unsplash.com/p/{slug}/d"},
                        }
                    ]
                },
            )
        return httpx.Response(200, json={})


def _provider(stub):
    return UnsplashProvider(KEY, httpx.Client(transport=httpx.MockTransport(stub)))


def _rows(engine):
    with Session(engine) as s:
        return {r.cuisine: r for r in s.scalars(select(CuisinePhoto))}


def test_generic_fetch_matches_dish_type_behavior():
    stub = Stub()
    provider = _provider(stub)
    a = provider.photo_for(DishType.pizza)
    b = provider.photo_for_query("pizza", photos_module.SEARCH_TERMS[DishType.pizza], None)
    assert a is not None and a == b
    assert stub.searches == ["margherita pizza"]  # cached under the same key


def test_cuisine_terms_cover_every_cuisine():
    assert set(CUISINE_SEARCH_TERMS) == set(Cuisine)


def test_apply_writes_one_row_per_cuisine(temp_engine):
    stub = Stub()
    with session_scope(temp_engine) as s:
        report = apply_cuisine_photos(s, _provider(stub))
    rows = _rows(temp_engine)
    assert set(rows) == {c.value for c in Cuisine} and report.updated == ALL
    row = rows["japanese"]
    assert row.photo_url == "https://images.unsplash.com/sushi"
    assert row.photo_credit == "Photo by Ann on Unsplash"
    assert (
        row.photo_credit_url
        == "https://unsplash.com/@ann?utm_source=dish_finder&utm_medium=referral"
    )


def test_rerun_skips_existing_rows_and_fills_missing(temp_engine):
    first = Stub(limit_after=5)
    with session_scope(temp_engine) as s:
        report = apply_cuisine_photos(s, _provider(first))
    assert report.updated == ALL[:5] and report.refused == ALL[5:] and report.skipped == []
    assert set(_rows(temp_engine)) == {c.value for c in ALL[:5]}

    second = Stub()
    with session_scope(temp_engine) as s:
        report = apply_cuisine_photos(s, _provider(second))
    assert report.updated == ALL[5:] and report.refused == []
    assert len(second.searches) == 15
    assert len(_rows(temp_engine)) == 20


def test_refresh_refetches_existing_rows(temp_engine):
    with session_scope(temp_engine) as s:
        apply_cuisine_photos(s, _provider(Stub()), only=[Cuisine.greek])
    stub = Stub()
    with session_scope(temp_engine) as s:
        assert apply_cuisine_photos(s, _provider(stub), only=[Cuisine.greek]).updated == []
    assert stub.searches == []
    with session_scope(temp_engine) as s:
        report = apply_cuisine_photos(s, _provider(stub), only=[Cuisine.greek], refresh=True)
    assert report.updated == [Cuisine.greek] and stub.searches == ["greek food"]
    assert len(_rows(temp_engine)) == 1


def test_failed_fetch_leaves_no_row_and_is_reported(temp_engine):
    stub = Stub(fail_for=("thai",))
    with session_scope(temp_engine) as s:
        report = apply_cuisine_photos(s, _provider(stub))
    assert report.skipped == [Cuisine.thai] and report.refused == []
    assert "thai" not in _rows(temp_engine) and len(_rows(temp_engine)) == 19


def test_dry_run_makes_no_request_and_no_write(temp_engine, monkeypatch, capsys):
    monkeypatch.setenv("UNSPLASH_ACCESS_KEY", KEY)

    def no_http(*a, **k):
        raise AssertionError("dry run must not build a provider")

    monkeypatch.setattr(httpx.Client, "send", no_http)
    code = main(["--dry-run"], engine_factory=lambda: temp_engine, photo_provider_factory=no_http)
    out = capsys.readouterr().out
    assert code == 0 and "dry run" in out and "20" in out and KEY not in out
    assert _rows(temp_engine) == {}


def test_cli_exit_codes_and_report_lines(temp_engine, capsys):
    stub = Stub(limit_after=2)
    code = main(
        [], engine_factory=lambda: temp_engine, photo_provider_factory=lambda: _provider(stub)
    )
    out = capsys.readouterr().out
    assert code == 2
    assert "mexican: photo saved" in out and "rate limited / key rejected" in out
    stub = Stub()
    code = main(
        [], engine_factory=lambda: temp_engine, photo_provider_factory=lambda: _provider(stub)
    )
    assert code == 0 and len(_rows(temp_engine)) == 20


def test_missing_key_is_a_clean_cli_error(temp_engine, monkeypatch, capsys):
    monkeypatch.delenv("UNSPLASH_ACCESS_KEY", raising=False)
    assert main([], engine_factory=lambda: temp_engine) == 2
    err = capsys.readouterr().err
    assert "UNSPLASH_ACCESS_KEY" in err and len(err.strip().splitlines()) == 1
    assert "Traceback" not in err and KEY not in err


def test_unmigrated_database_is_a_clean_cli_error(monkeypatch, capsys):
    monkeypatch.setenv("UNSPLASH_ACCESS_KEY", KEY)
    with temp_schema_engine("catalog", MetaData()) as bare:
        assert main([], engine_factory=lambda: bare) == 2
    err = capsys.readouterr().err
    assert "alembic upgrade head" in err and KEY not in err
