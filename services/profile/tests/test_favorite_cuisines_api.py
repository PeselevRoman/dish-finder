from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.main import app, get_session


@pytest.fixture
def client(temp_engine: Engine) -> Iterator[TestClient]:
    def override() -> Iterator[Session]:
        with Session(temp_engine) as s:
            yield s

    app.dependency_overrides[get_session] = override
    try:
        with TestClient(app, raise_server_exceptions=False) as c:
            yield c
    finally:
        app.dependency_overrides.clear()


def _put(client: TestClient, cuisines: list[str]):
    return client.put("/profile/favorite-cuisines", json={"cuisines": cuisines})


def test_put_cuisines_saves_and_returns_profile(client: TestClient) -> None:
    response = _put(client, ["italian", "thai"])
    assert response.status_code == 200
    body = response.json()
    assert body["favorite_cuisines"] == ["italian", "thai"]
    rows = [(p["type"], p["value"], p["weight"]) for p in body["preferables"]]
    assert rows == [("favorite_cuisine", "italian", 1.0), ("favorite_cuisine", "thai", 1.0)]
    assert client.get("/profile").json()["favorite_cuisines"] == ["italian", "thai"]


def test_put_replaces_previous_picks(client: TestClient) -> None:
    _put(client, ["italian", "thai"])
    assert _put(client, ["thai", "indian"]).json()["favorite_cuisines"] == ["thai", "indian"]


def test_empty_list_clears(client: TestClient) -> None:
    _put(client, ["italian"])
    response = _put(client, [])
    assert response.status_code == 200
    assert response.json()["favorite_cuisines"] == []
    assert response.json()["preferables"] == []


def test_unknown_cuisine_is_422(client: TestClient) -> None:
    response = _put(client, ["italian", "narnian"])
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION"
    assert client.get("/profile").json()["favorite_cuisines"] == []


def test_duplicates_are_collapsed(client: TestClient) -> None:
    assert _put(client, ["italian", "italian", "thai"]).json()["favorite_cuisines"] == [
        "italian",
        "thai",
    ]


def test_all_twenty_cuisines_with_repeats_are_accepted(client: TestClient) -> None:
    from dish_common.vocabulary import Cuisine

    values = [m.value for m in Cuisine]
    response = _put(client, values + values)
    assert response.status_code == 200
    assert response.json()["favorite_cuisines"] == values


def test_reset_removes_cuisine_picks(client: TestClient) -> None:
    _put(client, ["italian"])
    assert client.post("/profile/reset").status_code == 204
    body = client.get("/profile").json()
    assert body["favorite_cuisines"] == []
    assert body["preferables"] == []


def test_thumb_tag_rows_are_not_favorite_cuisines(client: TestClient) -> None:
    client.post("/profile/preferables", json={"type": "tag", "value": "cuisine:italian"})
    body = client.get("/profile").json()
    assert body["favorite_cuisines"] == []
    assert [p["type"] for p in body["preferables"]] == ["tag"]
