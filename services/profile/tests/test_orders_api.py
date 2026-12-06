from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app import orders
from app.main import app, get_session
from app.models import Order, Preferable

BODY = {"dish_id": 7, "restaurant_id": 3, "tags": ["cuisine:thai", "weight:light"]}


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


def _count(engine: Engine, model: type) -> int:
    with Session(engine) as s:
        return s.scalar(select(func.count()).select_from(model)) or 0


def test_order_creates_order_and_weights(client: TestClient, engine: Engine) -> None:
    response = client.post("/profile/orders", json=BODY)
    assert response.status_code == 201
    body = response.json()
    assert body["dish_id"] == 7
    assert isinstance(body["id"], int)
    assert "created_at" in body
    weights = {
        (p["type"], p["value"]): p["weight"] for p in client.get("/profile").json()["preferables"]
    }
    assert weights == {
        ("tag", "cuisine:thai"): 0.25,
        ("tag", "weight:light"): 0.25,
        ("restaurant", "3"): 0.25,
    }
    with Session(engine) as s:
        rows = s.scalars(select(Order)).all()
        assert [(o.dish_id, o.mock) for o in rows] == [(7, True)]


def test_repeat_orders_increase_and_cap(client: TestClient, engine: Engine) -> None:
    for _ in range(9):
        assert client.post("/profile/orders", json=BODY).status_code == 201
    prefs = client.get("/profile").json()["preferables"]
    assert len(prefs) == 3
    assert all(p["weight"] == 2.0 for p in prefs)
    assert _count(engine, Order) == 9


def test_order_never_lowers_weight_above_cap(client: TestClient) -> None:
    created = client.post(
        "/profile/preferables", json={"type": "tag", "value": "cuisine:thai", "weight": 5.0}
    )
    assert created.status_code in (200, 201)
    assert client.post("/profile/orders", json=BODY).status_code == 201
    weights = {
        (p["type"], p["value"]): p["weight"] for p in client.get("/profile").json()["preferables"]
    }
    assert weights[("tag", "cuisine:thai")] == 5.0
    assert weights[("tag", "weight:light")] == 0.25


def test_duplicate_tags_collapsed(client: TestClient) -> None:
    body = {**BODY, "tags": ["cuisine:thai", "cuisine:thai"]}
    assert client.post("/profile/orders", json=body).status_code == 201
    weights = {p["value"]: p["weight"] for p in client.get("/profile").json()["preferables"]}
    assert weights == {"cuisine:thai": 0.25, "3": 0.25}


def test_invalid_tag_rejected_and_nothing_saved(client: TestClient, engine: Engine) -> None:
    response = client.post("/profile/orders", json={**BODY, "tags": ["cuisine:nope"]})
    assert response.status_code == 422
    assert _count(engine, Order) == 0
    assert _count(engine, Preferable) == 0


def test_failure_rolls_back_everything(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(orders, "_raise_weight", boom)
    response = client.post("/profile/orders", json=BODY)
    assert response.status_code == 500
    assert _count(engine, Order) == 0
    assert _count(engine, Preferable) == 0


def test_order_leaves_favorites_alone(client: TestClient) -> None:
    assert client.put("/profile/favorites", json={"dish_ids": [5]}).status_code == 200
    assert client.post("/profile/orders", json=BODY).status_code == 201
    assert client.get("/profile").json()["favorites"] == [5]


def test_reset_removes_orders(client: TestClient, engine: Engine) -> None:
    client.post("/profile/orders", json=BODY)
    assert client.post("/profile/reset").status_code == 204
    assert _count(engine, Order) == 0
