import json

import httpx
import pytest
from dish_common import NotFoundError, UnavailableError

from app.clients import CanonicalDish, CatalogClient, ProfileClient, ProfileData


def _client(cls, handler):
    return cls("http://svc", 1.0, transport=httpx.MockTransport(handler))


def test_catalog_snapshot_success():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        return httpx.Response(200, json={"version": "v1", "dishes": []})

    assert _client(CatalogClient, handler).snapshot() == {"version": "v1", "dishes": []}
    assert seen["path"] == "/snapshot"


def test_profile_success_ignores_extra_fields():
    body = {
        "favorites": [1, 2],
        "hard_prefs": [{"id": 1, "type": "diet", "value": "vegan", "source": "x"}],
        "preferables": [{"id": 2, "type": "cuisine", "value": "thai", "weight": 0.5}],
        "extra": 1,
    }
    p = _client(ProfileClient, lambda r: httpx.Response(200, json=body)).profile()
    assert isinstance(p, ProfileData)
    assert p.favorites == [1, 2]
    assert (p.hard_prefs[0].type, p.hard_prefs[0].value) == ("diet", "vegan")
    assert p.preferables[0].weight == 0.5


def _connect_error(request):
    raise httpx.ConnectError("boom", request=request)


def _timeout(request):
    raise httpx.ReadTimeout("slow", request=request)


BAD = [
    _connect_error,
    _timeout,
    lambda r: httpx.Response(500, json={}),
    lambda r: httpx.Response(404, json={}),
    lambda r: httpx.Response(200, content=b"not json"),
    lambda r: httpx.Response(200, json=[1, 2]),
]


@pytest.mark.parametrize("handler", BAD)
def test_catalog_failures(handler):
    with pytest.raises(UnavailableError):
        _client(CatalogClient, handler).snapshot()


@pytest.mark.parametrize("handler", [*BAD, lambda r: httpx.Response(200, json={"favorites": "x"})])
def test_profile_failures(handler):
    with pytest.raises(UnavailableError):
        _client(ProfileClient, handler).profile()


def test_invalid_base_url_is_unavailable():
    client = CatalogClient(
        "http://bad host:::x", 1.0, transport=httpx.MockTransport(lambda r: None)
    )
    with pytest.raises(UnavailableError):
        client.snapshot()


def test_stream_error_is_unavailable():
    def handler(request):
        raise httpx.ReadError("cut", request=request)

    with pytest.raises(UnavailableError):
        _client(CatalogClient, handler).snapshot()


def test_catalog_dish_success():
    seen = {}

    def handler(request):
        seen["method"], seen["path"] = request.method, request.url.path
        body = {"id": 7, "restaurant_id": 3, "tags": {"cuisine": ["thai"]}, "name": "x"}
        return httpx.Response(200, json=body)

    d = _client(CatalogClient, handler).dish(7)
    assert d == CanonicalDish(id=7, restaurant_id=3, tags={"cuisine": ["thai"]})
    assert (seen["method"], seen["path"]) == ("GET", "/dishes/7")


def test_catalog_dish_404_is_not_found():
    with pytest.raises(NotFoundError, match="dish not found"):
        _client(CatalogClient, lambda r: httpx.Response(404, json={})).dish(7)


@pytest.mark.parametrize(
    "handler",
    [
        lambda r: httpx.Response(500, json={}),
        lambda r: httpx.Response(200, json={"id": 7}),
        lambda r: httpx.Response(200, json=[1]),
        _connect_error,
    ],
)
def test_catalog_dish_failures(handler):
    with pytest.raises(UnavailableError):
        _client(CatalogClient, handler).dish(7)


def test_add_hard_pref_posts_json():
    seen = {}

    def handler(request):
        seen["method"], seen["path"] = request.method, request.url.path
        seen["json"] = json.loads(request.content)
        return httpx.Response(201, json={})

    assert _client(ProfileClient, handler).add_hard_pref("diet", "vegan") is None
    assert (seen["method"], seen["path"]) == ("POST", "/profile/hard-prefs")
    assert seen["json"] == {"type": "diet", "value": "vegan", "source": "feedback"}


def test_add_hard_pref_conflict_is_ok():
    c = _client(ProfileClient, lambda r: httpx.Response(409, json={}))
    assert c.add_hard_pref("diet", "vegan") is None


@pytest.mark.parametrize("handler", [lambda r: httpx.Response(500, json={}), _timeout])
def test_add_hard_pref_failures(handler):
    with pytest.raises(UnavailableError):
        _client(ProfileClient, handler).add_hard_pref("diet", "vegan")


def test_create_order_returns_id():
    seen = {}

    def handler(request):
        seen["method"], seen["path"] = request.method, request.url.path
        seen["json"] = json.loads(request.content)
        return httpx.Response(201, json={"id": 42, "dish_id": 7, "created_at": "now"})

    assert _client(ProfileClient, handler).create_order(7, 3, ["cuisine:thai"]) == 42
    assert (seen["method"], seen["path"]) == ("POST", "/profile/orders")
    assert seen["json"] == {"dish_id": 7, "restaurant_id": 3, "tags": ["cuisine:thai"]}


@pytest.mark.parametrize(
    "handler",
    [
        lambda r: httpx.Response(500, json={}),
        lambda r: httpx.Response(201, json={"dish_id": 7}),
        lambda r: httpx.Response(201, json=[1]),
        _connect_error,
    ],
)
def test_create_order_failures(handler):
    with pytest.raises(UnavailableError):
        _client(ProfileClient, handler).create_order(7, 3, [])


def test_client_nudge_posts_expected_body():
    seen = {}

    def handler(request):
        seen["method"], seen["path"] = request.method, request.url.path
        seen["json"] = json.loads(request.content)
        return httpx.Response(204)

    nudges = [("cuisine:italian", -0.06), ("ingredient:garlic", -0.02)]
    assert _client(ProfileClient, handler).nudge(nudges) is None
    assert (seen["method"], seen["path"]) == ("POST", "/profile/nudges")
    assert seen["json"] == {
        "tags": [
            {"tag": "cuisine:italian", "delta": -0.06},
            {"tag": "ingredient:garlic", "delta": -0.02},
        ]
    }


@pytest.mark.parametrize("handler", [lambda r: httpx.Response(500, json={}), _timeout])
def test_client_nudge_failure_raises_unavailable(handler):
    with pytest.raises(UnavailableError):
        _client(ProfileClient, handler).nudge([("cuisine:italian", 0.06)])
