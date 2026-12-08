import logging

import httpx
import pytest
from dish_common.vocabulary import DishType
from dish_embeddings import FakeEmbeddingProvider

from app.seed import __main__ as cli
from app.seed import photos as photos_module
from app.seed.enrich import RuleEnricher
from app.seed.photos import (
    PINNED_PHOTOS,
    SEARCH_TERMS,
    NullPhotoProvider,
    Photo,
    UnsplashProvider,
    validate_photo_id,
)
from app.seed.pipeline import build_catalog, summarize

from .conftest import make_dish
from .test_cli import _parquet

SHIPPED_PINS = dict(PINNED_PHOTOS)
KEY = "SECRET-KEY-123"
UTM = "?utm_source=dish_finder&utm_medium=referral"


def _result(n: int = 1, html: str = "https://unsplash.com/@ann") -> dict:
    return {
        "results": [
            {
                "urls": {"regular": f"https://images.unsplash.com/photo-{n}"},
                "user": {"name": "Ann Lee", "links": {"html": html}},
                "links": {"download_location": f"https://api.unsplash.com/photos/{n}/download"},
            }
        ]
    }


def _provider(handler):
    calls: list[httpx.Request] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return handler(request)

    http = httpx.Client(transport=httpx.MockTransport(wrapped))
    return UnsplashProvider(KEY, http), calls


def _ok(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/search/photos":
        return httpx.Response(200, json=_result())
    return httpx.Response(200, json={"url": "x"})


def test_unsplash_maps_first_result_and_builds_credit_with_utm():
    provider, calls = _provider(_ok)
    photo = provider.photo_for(DishType.pizza)
    assert photo == Photo(
        url="https://images.unsplash.com/photo-1",
        credit="Photo by Ann Lee on Unsplash",
        credit_url="https://unsplash.com/@ann" + UTM,
    )
    search = calls[0]
    assert search.method == "GET"
    assert search.url.host == "api.unsplash.com" and search.url.path == "/search/photos"
    assert dict(search.url.params) == {
        "query": SEARCH_TERMS[DishType.pizza],
        "per_page": "1",
        "orientation": "squarish",
    }
    assert search.headers["Authorization"] == f"Client-ID {KEY}"
    assert search.headers["Accept-Version"] == "v1"


def test_credit_url_with_existing_query_string_appends_with_ampersand():
    def handler(request):
        if request.url.path == "/search/photos":
            return httpx.Response(200, json=_result(html="https://unsplash.com/@ann?x=1"))
        return httpx.Response(200, json={})

    provider, _ = _provider(handler)
    photo = provider.photo_for(DishType.soup)
    assert (
        photo.credit_url
        == "https://unsplash.com/@ann?x=1&utm_source=dish_finder&utm_medium=referral"
    )


def test_download_location_requested_once_per_used_photo():
    provider, calls = _provider(_ok)
    provider.photo_for(DishType.pizza)
    downloads = [c for c in calls if c.url.path.endswith("/download")]
    assert len(downloads) == 1
    assert str(downloads[0].url) == "https://api.unsplash.com/photos/1/download"
    assert downloads[0].headers["Authorization"] == f"Client-ID {KEY}"
    assert downloads[0].headers["Accept-Version"] == "v1"


def test_cache_one_search_per_dish_type():
    provider, calls = _provider(_ok)
    first = provider.photo_for(DishType.pasta)
    assert provider.photo_for(DishType.pasta) == first
    assert len(calls) == 2  # one search and one download ping


def test_cache_remembers_a_miss_too():
    provider, calls = _provider(lambda r: httpx.Response(200, json={"results": []}))
    assert provider.photo_for(DishType.pasta) is None
    assert provider.photo_for(DishType.pasta) is None
    assert len(calls) == 1


@pytest.mark.parametrize("status", [403, 429])
def test_rate_limit_stops_all_further_requests(status):
    provider, calls = _provider(lambda r: httpx.Response(status, text="Rate Limit Exceeded"))
    assert provider.rate_limited is False
    assert provider.photo_for(DishType.pizza) is None
    assert provider.rate_limited is True
    assert len(calls) == 1
    assert provider.photo_for(DishType.pasta) is None
    assert provider.photo_for(DishType.soup) is None
    assert len(calls) == 1


def test_rate_limit_on_download_ping_still_stops_further_requests():
    def handler(request):
        if request.url.path == "/search/photos":
            return httpx.Response(200, json=_result())
        return httpx.Response(429)

    provider, calls = _provider(handler)
    provider.photo_for(DishType.pizza)
    assert provider.rate_limited is True
    provider.photo_for(DishType.pasta)
    assert len(calls) == 2


def _raise_network(request):
    raise httpx.ConnectError("boom", request=request)


@pytest.mark.parametrize(
    "handler",
    [
        _raise_network,
        lambda r: httpx.Response(200, json={"results": []}),
        lambda r: httpx.Response(200, text="not json"),
        lambda r: httpx.Response(200, json={"results": [{"urls": {}}]}),
        lambda r: httpx.Response(200, json={"results": [{"urls": {"regular": "u"}, "user": {}}]}),
        lambda r: httpx.Response(200, json=[1, 2]),
        lambda r: httpx.Response(500),
        lambda r: httpx.Response(404),
    ],
    ids=["network", "empty", "bad-json", "no-fields", "no-user-name", "wrong-shape", "500", "404"],
)
def test_network_error_or_empty_results_returns_none(handler):
    provider, calls = _provider(handler)
    assert provider.photo_for(DishType.pizza) is None
    assert provider.rate_limited is False
    assert len(calls) == 1
    assert provider.photo_for(DishType.pasta) is None  # next types are still tried
    assert len(calls) == 2


def test_failed_download_ping_does_not_drop_the_photo():
    def handler(request):
        if request.url.path == "/search/photos":
            return httpx.Response(200, json=_result())
        return httpx.Response(500)

    provider, _ = _provider(handler)
    assert provider.photo_for(DishType.pizza) is not None


def test_key_never_in_exception_or_log(caplog):
    def handler(request):
        raise httpx.ConnectError(
            f"cannot reach {request.headers['Authorization']}", request=request
        )

    caplog.set_level(logging.DEBUG)
    provider, _ = _provider(handler)
    assert provider.photo_for(DishType.pizza) is None
    provider2, _ = _provider(lambda r: httpx.Response(429))
    provider2.photo_for(DishType.pizza)
    provider3, _ = _provider(lambda r: httpx.Response(200, text="garbage"))
    provider3.photo_for(DishType.pizza)
    assert KEY not in caplog.text
    for p in (provider, provider2, provider3):
        assert KEY not in repr(p) and KEY not in str(p)
        assert KEY not in str(vars(p).get("_http", "")) and KEY not in repr(vars(p).get("_cache"))


def test_search_terms_cover_every_dish_type():
    assert set(SEARCH_TERMS) == set(DishType)
    assert all(term.strip() for term in SEARCH_TERMS.values())


def test_null_provider_always_returns_none():
    assert all(NullPhotoProvider().photo_for(t) is None for t in DishType)


def test_null_provider_used_without_key_or_in_dry_run(monkeypatch):
    monkeypatch.delenv("UNSPLASH_ACCESS_KEY", raising=False)
    assert isinstance(cli.default_photo_provider(dry_run=False), NullPhotoProvider)
    monkeypatch.setenv("UNSPLASH_ACCESS_KEY", KEY)
    assert isinstance(cli.default_photo_provider(dry_run=True), NullPhotoProvider)
    assert isinstance(cli.default_photo_provider(dry_run=False), UnsplashProvider)


def test_dry_run_with_key_set_makes_no_unsplash_call_and_prints_zero_photos(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.setenv("UNSPLASH_ACCESS_KEY", KEY)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    src = _parquet(tmp_path / "m.parquet")
    assert cli.main(["--dry-run", "--source", str(src)]) == 0
    out = capsys.readouterr().out
    assert "photos: 0 of 19 dish types, 0 dishes" in out
    assert KEY not in out


class _FixedProvider:
    rate_limited = False
    unauthorized = False

    def __init__(self, covered):
        self.covered = covered

    def photo_for(self, dish_type):
        if dish_type.value in self.covered:
            return Photo(f"https://img/{dish_type.value}", "Photo by A on Unsplash", "https://u/a")
        return None


def _rows(n=12):
    return [make_dish(i, dish_name=f"Dish {i}", ingredients="onion") for i in range(1, n + 1)]


def _mixed_rows():
    names = ["Margherita Pizza", "Tomato Soup", "Beef Burger", "Chocolate Cake"]
    return [make_dish(i, dish_name=names[i % 4], ingredients="onion") for i in range(1, 13)]


def test_photo_fields_all_or_none_on_every_dish():
    probe = build_catalog(_mixed_rows(), RuleEnricher(), FakeEmbeddingProvider())
    types = sorted({dict(d.tags)["dish_type"] for d in probe.dishes})
    assert len(types) >= 2
    covered = set(types[::2])
    assert covered and covered != set(types)
    data = build_catalog(
        _mixed_rows(), RuleEnricher(), FakeEmbeddingProvider(), photos=_FixedProvider(covered)
    )
    for dish in data.dishes:
        fields = (dish.photo_url, dish.photo_credit, dish.photo_credit_url)
        assert all(f is not None for f in fields) or all(f is None for f in fields)
        assert (dish.photo_url is not None) == (dict(dish.tags)["dish_type"] in covered)
    with_photo = sum(1 for d in data.dishes if d.photo_url)
    assert 0 < with_photo < len(data.dishes)
    line = f"photos: {len(covered)} of 19 dish types, {with_photo} dishes"
    assert line in summarize(data)


def test_build_without_provider_means_no_photos_and_zero_summary_line():
    data = build_catalog(_rows(), RuleEnricher(), FakeEmbeddingProvider())
    assert all(d.photo_url is None and d.photo_credit_url is None for d in data.dishes)
    summary = summarize(data)
    assert "photos: 0 of 19 dish types, 0 dishes" in summary
    assert "rate limited" not in summary


def test_summary_mentions_rate_limit():
    provider = _FixedProvider(set())
    provider.rate_limited = True
    data = build_catalog(_rows(), RuleEnricher(), FakeEmbeddingProvider(), photos=provider)
    assert "unsplash rate limited" in summarize(data)


def test_main_uses_injected_photo_provider_and_stores_credit_url(tmp_path, temp_engine, capsys):
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.models import Dish

    src = _parquet(tmp_path / "m.parquet")
    all_types = {t.value for t in DishType}
    kw = {
        "embedder_factory": FakeEmbeddingProvider,
        "enricher_factory": RuleEnricher,
        "engine_factory": lambda: temp_engine,
        "photo_provider_factory": lambda: _FixedProvider(all_types),
    }
    assert cli.main(["--source", str(src)], **kw) == 0
    with Session(temp_engine) as s:
        dishes = list(s.scalars(select(Dish)))
    assert dishes and all(d.photo_credit_url == "https://u/a" for d in dishes)
    assert "photos: 1 of 19 dish types, 8 dishes" in capsys.readouterr().out


def test_summary_mentions_rejected_key():
    provider = _FixedProvider(set())
    provider.unauthorized = True
    data = build_catalog(_rows(), RuleEnricher(), FakeEmbeddingProvider(), photos=provider)
    assert "unsplash key rejected" in summarize(data)


def test_401_latches_like_rate_limit():
    provider, calls = _provider(lambda r: httpx.Response(401))
    assert provider.photo_for(DishType.pizza) is None
    assert provider.unauthorized is True and provider.rate_limited is False
    assert provider.photo_for(DishType.soup) is None
    assert len(calls) == 1


def _with_download(url):
    def handler(request):
        if request.url.path == "/search/photos":
            body = _result()
            body["results"][0]["links"]["download_location"] = url
            return httpx.Response(200, json=body)
        return httpx.Response(200, json={})

    return handler


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example.com/photos/1/download",
        "http://api.unsplash.com/photos/1/download",
        "https://api.unsplash.com.evil.example.com/photos/1/download",
        "https://api.unsplash.com:8443/photos/1/download",
        "ftp://api.unsplash.com/x",
        "/photos/1/download",
        "https://exa mple.com/\x00",
    ],
)
def test_download_location_off_host_is_not_pinged_but_photo_is_kept(url, caplog):
    caplog.set_level(logging.DEBUG)
    provider, calls = _provider(_with_download(url))
    photo = provider.photo_for(DishType.pizza)
    assert photo is not None and photo.url == "https://images.unsplash.com/photo-1"
    assert [c.url.path for c in calls] == ["/search/photos"]
    assert KEY not in caplog.text and "evil.example.com" not in caplog.text


def test_every_request_goes_to_api_unsplash_com_over_https():
    provider, calls = _provider(_ok)
    for dish_type in (DishType.pizza, DishType.soup, DishType.burger):
        provider.photo_for(dish_type)
    assert len(calls) == 6
    assert {(c.url.scheme, c.url.host) for c in calls} == {("https", "api.unsplash.com")}


def test_invalid_url_from_httpx_returns_none_without_leaking(caplog):
    caplog.set_level(logging.DEBUG)

    def handler(request):
        raise httpx.InvalidURL(f"bad url with {request.headers['Authorization']}")

    provider, _ = _provider(handler)
    assert provider.photo_for(DishType.pizza) is None
    assert KEY not in caplog.text


def test_invalid_url_on_the_ping_keeps_the_photo(caplog):
    caplog.set_level(logging.DEBUG)

    def handler(request):
        if request.url.path == "/search/photos":
            return httpx.Response(200, json=_result())
        raise httpx.InvalidURL(f"bad {request.headers['Authorization']}")

    provider, _ = _provider(handler)
    assert provider.photo_for(DishType.pizza) is not None
    assert KEY not in caplog.text


def test_default_provider_client_is_closed_after_the_run(tmp_path, monkeypatch):
    closed = []

    class Spy(UnsplashProvider):
        def close(self):
            closed.append(True)
            super().close()

    monkeypatch.setenv("UNSPLASH_ACCESS_KEY", KEY)
    monkeypatch.setattr(cli, "UnsplashProvider", Spy)
    monkeypatch.setattr(
        cli,
        "default_photo_provider",
        lambda dry_run: Spy(
            KEY,
            httpx.Client(
                transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"results": []}))
            ),
        ),
    )
    monkeypatch.delenv("DATABASE_URL", raising=False)
    src = _parquet(tmp_path / "m.parquet")
    assert cli.main(["--dry-run", "--source", str(src)]) == 0
    assert closed == [True]


@pytest.fixture(autouse=True)
def _no_pins(monkeypatch):
    """The search tests above run without pins; pinned tests set their own."""
    monkeypatch.setattr(photos_module, "PINNED_PHOTOS", {})


PIN = "AbCdEf12345"


def _pinned_body(n: int = 7, html: str = "https://unsplash.com/@bob") -> dict:
    return {
        "urls": {"regular": f"https://images.unsplash.com/pinned-{n}"},
        "user": {"name": "Bob Ray", "links": {"html": html}},
        "links": {"download_location": f"https://api.unsplash.com/photos/{PIN}/download"},
    }


def _pin(monkeypatch, dish_type=DishType.pizza, photo_id=PIN):
    monkeypatch.setattr(photos_module, "PINNED_PHOTOS", {dish_type: photo_id})


def _pinned_ok(request: httpx.Request) -> httpx.Response:
    if request.url.path == f"/photos/{PIN}":
        return httpx.Response(200, json=_pinned_body())
    if request.url.path == "/search/photos":
        return httpx.Response(200, json=_result())
    return httpx.Response(200, json={})


def test_pizza_is_pinned_to_the_chosen_photo_id():
    assert SHIPPED_PINS[DishType("pizza")] == "iKm08jvdtxY"


def test_no_photo_is_pinned_twice_across_dish_types_and_cuisines():
    from app.seed.photos import PINNED_CUISINE_PHOTOS

    ids = [*SHIPPED_PINS.values(), *PINNED_CUISINE_PHOTOS.values()]
    assert len(ids) == len(set(ids))
    for photo_id in PINNED_CUISINE_PHOTOS.values():
        assert validate_photo_id(photo_id) == photo_id


def test_every_shipped_pin_is_a_valid_photo_id():
    for photo_id in SHIPPED_PINS.values():
        assert validate_photo_id(photo_id) == photo_id


def test_pinned_type_fetches_photo_by_id_not_search(monkeypatch):
    _pin(monkeypatch)
    provider, calls = _provider(_pinned_ok)
    photo = provider.photo_for(DishType.pizza)
    assert photo.url == "https://images.unsplash.com/pinned-7"
    assert [c.url.path for c in calls] == [f"/photos/{PIN}", f"/photos/{PIN}/download"]
    assert not any(c.url.path == "/search/photos" for c in calls)
    assert calls[0].method == "GET"
    assert calls[0].headers["Authorization"] == f"Client-ID {KEY}"
    assert calls[0].headers["Accept-Version"] == "v1"
    provider.photo_for(DishType.soup)  # an unpinned type still searches
    assert calls[-2].url.path == "/search/photos"


def test_pinned_photo_builds_same_credit_and_utm(monkeypatch):
    _pin(monkeypatch)
    provider, _ = _provider(_pinned_ok)
    assert provider.photo_for(DishType.pizza) == Photo(
        url="https://images.unsplash.com/pinned-7",
        credit="Photo by Bob Ray on Unsplash",
        credit_url="https://unsplash.com/@bob" + UTM,
    )
    provider2, _ = _provider(
        lambda r: httpx.Response(200, json=_pinned_body(html="https://unsplash.com/@bob?x=1"))
    )
    assert provider2.photo_for(DishType.pizza).credit_url == (
        "https://unsplash.com/@bob?x=1&utm_source=dish_finder&utm_medium=referral"
    )


def test_one_download_ping_per_pinned_photo(monkeypatch):
    _pin(monkeypatch)
    provider, calls = _provider(_pinned_ok)
    first = provider.photo_for(DishType.pizza)
    assert provider.photo_for(DishType.pizza) == first  # cached per dish type
    assert [c.url.path for c in calls].count(f"/photos/{PIN}/download") == 1
    assert len(calls) == 2


@pytest.mark.parametrize(
    "handler",
    [
        lambda r: httpx.Response(404),
        lambda r: httpx.Response(500),
        _raise_network,
        lambda r: httpx.Response(200, text="not json"),
        lambda r: httpx.Response(200, json={"urls": {}}),
        lambda r: httpx.Response(200, json=[1]),
    ],
    ids=["404", "500", "network", "bad-json", "missing-fields", "wrong-shape"],
)
def test_pinned_fetch_failure_falls_back_to_search(monkeypatch, caplog, handler):
    _pin(monkeypatch)
    caplog.set_level(logging.DEBUG)

    def routed(request):
        if request.url.path == "/search/photos":
            return httpx.Response(200, json=_result())
        if request.url.path == f"/photos/{PIN}":
            return handler(request)
        return httpx.Response(200, json={})

    provider, calls = _provider(routed)
    photo = provider.photo_for(DishType.pizza)
    assert photo.url == "https://images.unsplash.com/photo-1"
    assert [c.url.path for c in calls][:2] == [f"/photos/{PIN}", "/search/photos"]
    assert KEY not in caplog.text
    assert provider.rate_limited is False


@pytest.mark.parametrize("status", [401, 403, 429])
def test_rate_limit_latches_for_pinned_requests(monkeypatch, status):
    _pin(monkeypatch)
    provider, calls = _provider(lambda r: httpx.Response(status))
    assert provider.photo_for(DishType.pizza) is None
    assert provider.rate_limited is (status != 401)
    assert provider.unauthorized is (status == 401)
    assert len(calls) == 1  # no fallback search after a refusal
    assert provider.photo_for(DishType.soup) is None
    assert provider.photo_for(DishType.pizza) is None
    assert len(calls) == 1


def test_rate_limit_on_pinned_download_ping_latches(monkeypatch):
    _pin(monkeypatch)

    def handler(request):
        if request.url.path == f"/photos/{PIN}":
            return httpx.Response(200, json=_pinned_body())
        return httpx.Response(429)

    provider, calls = _provider(handler)
    assert provider.photo_for(DishType.pizza) is not None
    assert provider.rate_limited is True
    assert provider.photo_for(DishType.soup) is None
    assert len(calls) == 2


@pytest.mark.parametrize(
    "bad",
    ["../x", "a/b/c/d/e/f", "abc def ghi", "short", "x" * 21, "", "RqciGS0ypi\u00e9", "ab\ncdefgh",
     "abc?x=1&yy", "..%2f..%2fxx"],
)  # fmt: skip
def test_invalid_photo_id_is_rejected(bad, monkeypatch):
    with pytest.raises(ValueError):
        validate_photo_id(bad)
    _pin(monkeypatch, photo_id=bad)
    provider, calls = _provider(_pinned_ok)
    assert provider.photo_for(DishType.pizza).url == "https://images.unsplash.com/photo-1"
    assert next(c.url.path for c in calls) == "/search/photos"  # the bad id is never requested


@pytest.mark.parametrize("good", ["RqciGS0ypi0", "a_b-c1", "x" * 20, "A" * 6])
def test_valid_photo_ids_are_accepted(good):
    assert validate_photo_id(good) == good


def test_pinned_request_uses_only_api_unsplash_host_and_key_not_logged(monkeypatch, caplog):
    _pin(monkeypatch)
    caplog.set_level(logging.DEBUG)
    provider, calls = _provider(_pinned_ok)
    provider.photo_for(DishType.pizza)
    assert {(c.url.scheme, c.url.host, c.url.port) for c in calls} == {
        ("https", "api.unsplash.com", None)
    }
    off = _pinned_body()
    off["links"]["download_location"] = "https://evil.example.com/x"
    provider2, calls2 = _provider(lambda r: httpx.Response(200, json=off))
    assert provider2.photo_for(DishType.pizza) is not None
    assert len(calls2) == 1  # no ping to a foreign host
    provider3, _ = _provider(lambda r: _raise_network(r))
    provider3.photo_for(DishType.pizza)
    assert KEY not in caplog.text and "evil.example.com" not in caplog.text


def test_fallback_to_search_can_be_disabled(monkeypatch):
    _pin(monkeypatch)
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(404) if r.url.path.startswith("/photos/") else _ok(r)
        )
    )
    provider = UnsplashProvider(KEY, http, fallback_to_search=False)
    assert provider.photo_for(DishType.pizza) is None
    assert provider.rate_limited is False
