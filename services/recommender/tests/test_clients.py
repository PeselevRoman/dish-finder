import httpx
import pytest
from dish_common import UnavailableError

from app.clients import CatalogClient, ProfileClient, ProfileData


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
