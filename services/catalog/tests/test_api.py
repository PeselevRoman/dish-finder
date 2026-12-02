import hashlib
import subprocess
import sys
from collections.abc import Iterator
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.main import app, get_session
from app.models import Dish, DishTag, Restaurant

MODEL = "fake-model"


def vec(seed: int, n: int = 1024) -> list[float]:
    return [float((seed + i) % 7) / 7 for i in range(n)]


def make_dish(i: int, rid: int, **kw: object) -> Dish:
    fields: dict[str, object] = {
        "id": i,
        "restaurant_id": rid,
        "name": f"Dish {i}",
        "description": f"Desc {i}",
        "price": Decimal("9.50"),
        "embedding": vec(i),
        "embedding_model": MODEL,
        "published": True,
    }
    fields.update(kw)
    return Dish(**fields)


@pytest.fixture
def engine(temp_engine: Engine) -> Engine:
    with Session(temp_engine) as s:
        s.add_all(
            [
                Restaurant(id=1, name="Roma", cuisine="italian"),
                Restaurant(id=2, name="Tokyo", cuisine="japanese"),
                Restaurant(id=3, name="Closed", cuisine="italian", active=False),
            ]
        )
        s.flush()
        s.add_all(
            [
                make_dish(1, 1),
                make_dish(2, 1),
                make_dish(3, 1),
                make_dish(4, 2),
                make_dish(5, 2),
                make_dish(6, 2, published=False),
            ]
        )
        s.flush()
        s.add_all(
            [
                DishTag(dish_id=1, group="diet", value="vegan"),
                DishTag(dish_id=1, group="diet", value="halal"),
                DishTag(dish_id=1, group="spice", value="mild"),
            ]
        )
        s.commit()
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


def test_list_dishes_excludes_unpublished(client: TestClient) -> None:
    body = client.get("/dishes").json()
    assert [d["id"] for d in body] == [1, 2, 3, 4, 5]
    first = body[0]
    assert first["restaurant_name"] == "Roma"
    assert first["cuisine"] == "italian"
    assert first["price"] == 9.5
    assert first["tags"] == {"diet": ["halal", "vegan"], "spice": ["mild"]}
    assert "embedding" not in first


def test_get_dish_returns_item(client: TestClient) -> None:
    assert client.get("/dishes/4").json()["restaurant_name"] == "Tokyo"


def test_get_unpublished_dish_is_404_problem_json(client: TestClient) -> None:
    for dish_id in (6, 999):
        r = client.get(f"/dishes/{dish_id}")
        assert r.status_code == 404
        assert r.headers["content-type"].startswith("application/problem+json")
        assert r.json()["code"] == "NOT_FOUND"


def test_list_dishes_filters_by_cuisine_and_paginates(client: TestClient) -> None:
    ids = [d["id"] for d in client.get("/dishes", params={"cuisine": "italian"}).json()]
    assert ids == [1, 2, 3]
    page = client.get("/dishes", params={"cuisine": "italian", "limit": 2, "offset": 1}).json()
    assert [d["id"] for d in page] == [2, 3]


@pytest.mark.parametrize("params", [{"limit": 201}, {"limit": 0}, {"offset": -1}])
def test_bad_pagination_is_422(client: TestClient, params: dict[str, int]) -> None:
    r = client.get("/dishes", params=params)
    assert r.status_code == 422
    assert r.json()["code"] == "VALIDATION"


def test_restaurants_active_only_and_404(client: TestClient) -> None:
    assert [r["id"] for r in client.get("/restaurants").json()] == [1, 2]
    assert client.get("/restaurants/1").json() == {"id": 1, "name": "Roma", "cuisine": "italian"}
    for rid in (3, 99):
        r = client.get(f"/restaurants/{rid}")
        assert r.status_code == 404
        assert r.json()["code"] == "NOT_FOUND"


def test_snapshot_contains_only_published_dishes_with_embeddings(
    client: TestClient, engine: Engine
) -> None:
    with Session(engine) as s:
        s.execute(update(Dish).where(Dish.id == 5).values(embedding=None))
        s.commit()
    body = client.get("/snapshot").json()
    assert [d["id"] for d in body["dishes"]] == [1, 2, 3, 4]
    assert body["dishes"][0]["tags"]["diet"] == ["halal", "vegan"]
    assert body["dishes"][0]["restaurant_name"] == "Roma"


def test_snapshot_has_one_model_and_consistent_dimensions(client: TestClient) -> None:
    body = client.get("/snapshot").json()
    assert body["embedding_model"] == MODEL
    assert body["dimensions"] == 1024
    assert all(len(d["embedding"]) == 1024 for d in body["dishes"])


def test_snapshot_version_changes_when_a_dish_is_unpublished(
    client: TestClient, engine: Engine
) -> None:
    before = client.get("/snapshot").json()["version"]
    assert client.get("/snapshot").json()["version"] == before
    with Session(engine) as s:
        s.execute(update(Dish).where(Dish.id == 5).values(published=False))
        s.commit()
    assert client.get("/snapshot").json()["version"] != before


def test_snapshot_of_empty_catalog_is_empty_not_error(client: TestClient, engine: Engine) -> None:
    with Session(engine) as s:
        s.execute(update(Dish).values(published=False))
        s.commit()
    r = client.get("/snapshot")
    assert r.status_code == 200
    body = r.json()
    assert body["dishes"] == []
    assert body["embedding_model"] is None
    assert body["dimensions"] is None
    # layout: "<ids joined by ','>\n<model>\n<count>" -> "\n\n0" when empty
    assert body["version"] == hashlib.sha256(b"\n\n0").hexdigest()


def test_snapshot_version_matches_documented_hash(client: TestClient) -> None:
    # Hashed string layout: "<sorted ids joined by ','>\n<embedding model>\n<row count>"
    expected = hashlib.sha256(f"1,2,3,4,5\n{MODEL}\n5".encode()).hexdigest()
    assert client.get("/snapshot").json()["version"] == expected


def test_snapshot_version_changes_when_only_model_changes(
    client: TestClient, engine: Engine
) -> None:
    before = client.get("/snapshot").json()["version"]
    with Session(engine) as s:
        s.execute(update(Dish).values(embedding_model="model-2"))
        s.commit()
    after = client.get("/snapshot").json()
    assert after["version"] == hashlib.sha256(b"1,2,3,4,5\nmodel-2\n5").hexdigest()
    assert after["version"] != before


def test_unknown_or_miscased_cuisine_is_422_validation(client: TestClient) -> None:
    for value in ("Italian", "klingon"):
        r = client.get("/dishes", params={"cuisine": value})
        assert r.status_code == 422
        assert r.headers["content-type"].startswith("application/problem+json")
        assert r.json()["code"] == "VALIDATION"


def test_valid_cuisine_still_filters(client: TestClient) -> None:
    ids = [d["id"] for d in client.get("/dishes", params={"cuisine": "japanese"}).json()]
    assert ids == [4, 5]


def test_routes_importable_first_in_fresh_interpreter() -> None:
    subprocess.run([sys.executable, "-c", "import app.routes"], check=True)


def test_main_get_session_is_the_override_key(engine: Engine) -> None:
    from app import deps

    assert get_session is deps.get_session

    def override() -> Iterator[Session]:
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = override
    try:
        with TestClient(app) as c:
            assert c.get("/restaurants/1").status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_snapshot_null_model_with_embedding_is_500_internal(
    client: TestClient, engine: Engine
) -> None:
    with Session(engine) as s:
        s.execute(update(Dish).where(Dish.id == 2).values(embedding_model=None))
        s.commit()
    r = client.get("/snapshot")
    assert r.status_code == 500
    assert r.json()["code"] == "INTERNAL"


@pytest.mark.parametrize("change", [{"embedding_model": "other-model"}, {"embedding": vec(1, 512)}])
def test_snapshot_inconsistent_embeddings_is_500_internal(
    client: TestClient, engine: Engine, change: dict[str, object]
) -> None:
    with Session(engine) as s:
        s.execute(update(Dish).where(Dish.id == 2).values(**change))
        s.commit()
    r = client.get("/snapshot")
    assert r.status_code == 500
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["code"] == "INTERNAL"
