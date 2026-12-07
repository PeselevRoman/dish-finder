from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.main import app, get_session
from app.models import DemoUser, Preferable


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


def _weights(client: TestClient) -> dict[tuple[str, str], float]:
    return {
        (p["type"], p["value"]): p["weight"] for p in client.get("/profile").json()["preferables"]
    }


def _seed(engine: Engine, value: str, weight: float) -> None:
    with Session(engine) as s:
        s.merge(DemoUser(id=1))
        s.add(Preferable(user_id=1, type="tag", value=value, weight=weight))
        s.commit()


def _nudge(client: TestClient, *items: tuple[str, float]) -> Response:
    return client.post("/profile/nudges", json={"tags": [{"tag": t, "delta": d} for t, d in items]})


def test_nudge_creates_row_with_delta(client: TestClient) -> None:
    response = _nudge(client, ("cuisine:italian", -0.06))
    assert response.status_code == 204
    assert _weights(client) == {("tag", "cuisine:italian"): pytest.approx(-0.06)}


def test_nudge_adds_to_existing_order_weight(client: TestClient) -> None:
    body = {"dish_id": 7, "restaurant_id": 3, "tags": ["cuisine:italian"]}
    assert client.post("/profile/orders", json=body).status_code == 201
    assert _nudge(client, ("cuisine:italian", -0.06)).status_code == 204
    assert _weights(client)[("tag", "cuisine:italian")] == pytest.approx(0.19)


def test_nudge_clamps_at_floor_and_cap(client: TestClient, engine: Engine) -> None:
    _seed(engine, "cuisine:italian", 1.99)
    _seed(engine, "cuisine:thai", -1.99)
    assert _nudge(client, ("cuisine:italian", 0.06), ("cuisine:thai", -0.06)).status_code == 204
    weights = _weights(client)
    assert weights[("tag", "cuisine:italian")] == 2.0
    assert weights[("tag", "cuisine:thai")] == -2.0


def test_duplicate_tags_in_one_call_are_summed(client: TestClient, engine: Engine) -> None:
    response = _nudge(client, ("cuisine:italian", 0.03), ("cuisine:italian", 0.04))
    assert response.status_code == 204
    assert _weights(client) == {("tag", "cuisine:italian"): pytest.approx(0.07)}
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(Preferable)) == 1


@pytest.mark.parametrize(
    "raw",
    [
        '{"tags": [{"tag": "cuisine:italian", "delta": 0.5}]}',
        '{"tags": [{"tag": "cuisine:italian", "delta": NaN}]}',
        '{"tags": [{"tag": "cuisine:italian", "delta": Infinity}]}',
        '{"tags": [{"tag": "cuisine:italian", "delta": -Infinity}]}',
        '{"tags": [{"tag": "cuisine:italian", "delta": 0}]}',
        '{"tags": [{"tag": "cuisine:atlantis", "delta": 0.05}]}',
        '{"tags": []}',
        '{"tags": ' + str([{"tag": "cuisine:italian", "delta": 0.01}] * 41).replace("'", '"') + "}",
    ],
)
def test_rejects_bad_input(client: TestClient, engine: Engine, raw: str) -> None:
    response = client.post(
        "/profile/nudges", content=raw, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(Preferable)) == 0
