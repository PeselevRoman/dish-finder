from collections.abc import Iterator

import pytest
from dish_common.vocabulary import Ingredient
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.main import app, get_session
from app.models import DemoUser

INGREDIENT = Ingredient("cilantro").value


@pytest.fixture
def engine(temp_engine: Engine) -> Engine:
    return temp_engine


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    def override() -> Iterator[Session]:
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = override
    try:
        with TestClient(app, raise_server_exceptions=False) as c:
            yield c
    finally:
        app.dependency_overrides.clear()


def test_get_profile_returns_empty_demo_user(client: TestClient) -> None:
    response = client.get("/profile")
    assert response.status_code == 200
    assert response.json() == {"favorites": [], "hard_prefs": [], "preferables": []}


def test_put_favorites_replaces_previous_favorites(client: TestClient) -> None:
    first = client.put("/profile/favorites", json={"dish_ids": [3, 1, 3]})
    assert first.status_code == 200
    assert first.json()["favorites"] == [3, 1]
    second = client.put("/profile/favorites", json={"dish_ids": [7]})
    body = second.json()
    assert body["favorites"] == [7]
    assert [p["type"] for p in body["preferables"]] == ["dish"]
    assert body["preferables"][0]["weight"] == 1.0
    assert client.get("/profile").json()["favorites"] == [7]


def test_add_hard_pref_then_list_then_delete(client: TestClient) -> None:
    created = client.post(
        "/profile/hard-prefs",
        json={"type": "hated_ingredient", "value": INGREDIENT, "source": "onboarding"},
    )
    assert created.status_code == 201
    pref = created.json()
    assert pref["type"] == "hated_ingredient"
    assert pref["value"] == INGREDIENT
    assert pref["source"] == "onboarding"
    assert client.get("/profile").json()["hard_prefs"] == [pref]
    assert client.delete(f"/profile/hard-prefs/{pref['id']}").status_code == 204
    assert client.get("/profile").json()["hard_prefs"] == []


def test_duplicate_hard_pref_is_conflict(client: TestClient) -> None:
    body = {"type": "banned_dish", "value": "42", "source": "settings"}
    assert client.post("/profile/hard-prefs", json=body).status_code == 201
    response = client.post("/profile/hard-prefs", json=body)
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT"


def test_hated_ingredient_outside_vocabulary_is_validation_error(client: TestClient) -> None:
    response = client.post(
        "/profile/hard-prefs",
        json={"type": "hated_ingredient", "value": "dragonfruit foam", "source": "settings"},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION"
    bad_type = client.post(
        "/profile/hard-prefs", json={"type": "nope", "value": "1", "source": "settings"}
    )
    assert bad_type.status_code == 422
    assert bad_type.json()["code"] == "VALIDATION"


def test_tag_preferable_must_be_valid_group_value(client: TestClient) -> None:
    for bad in ["diet:dragonfruit foam", "nogroup:vegan", "vegan", "ingredient:dragonfruit foam"]:
        response = client.post("/profile/preferables", json={"type": "tag", "value": bad})
        assert response.status_code == 422, bad
        assert response.json()["code"] == "VALIDATION"
    ok = client.post(
        "/profile/preferables", json={"type": "tag", "value": "diet:vegan", "weight": 0.5}
    )
    assert ok.status_code == 201
    assert ok.json()["value"] == "diet:vegan"
    assert ok.json()["weight"] == 0.5


def test_put_favorites_leaves_tag_preferables_untouched(client: TestClient) -> None:
    client.post("/profile/preferables", json={"type": "tag", "value": "diet:vegan"})
    body = client.put("/profile/favorites", json={"dish_ids": [1]}).json()
    assert sorted(p["type"] for p in body["preferables"]) == ["dish", "tag"]


def test_delete_unknown_hard_pref_is_not_found(client: TestClient) -> None:
    response = client.delete("/profile/hard-prefs/9999")
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


def test_reset_clears_everything_and_is_idempotent(client: TestClient) -> None:
    client.put("/profile/favorites", json={"dish_ids": [1, 2]})
    client.post(
        "/profile/hard-prefs", json={"type": "banned_dish", "value": "5", "source": "feedback"}
    )
    assert client.post("/profile/reset").status_code == 204
    assert client.post("/profile/reset").status_code == 204
    assert client.get("/profile").json() == {"favorites": [], "hard_prefs": [], "preferables": []}


def test_reset_recreates_demo_user_if_missing(client: TestClient, engine: Engine) -> None:
    with Session(engine) as s:
        s.execute(delete(DemoUser))
        s.commit()
    assert client.post("/profile/reset").status_code == 204
    assert client.get("/profile").status_code == 200
    with Session(engine) as s:
        assert s.get(DemoUser, 1) is not None
