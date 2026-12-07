from collections.abc import Iterator

import pytest
from dish_common.vocabulary import Cuisine
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.main import app, get_session
from app.models import CuisinePhoto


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


def test_cuisines_lists_all_vocabulary_in_order(client: TestClient) -> None:
    response = client.get("/cuisines")
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 20
    assert [c["cuisine"] for c in body] == [c.value for c in Cuisine]
    for item in body:
        assert item["photo_url"] is None
        assert item["photo_credit"] is None
        assert item["photo_credit_url"] is None


def test_cuisines_include_photo_fields_when_present(
    client: TestClient, temp_engine: Engine
) -> None:
    with Session(temp_engine) as s:
        s.add(
            CuisinePhoto(
                cuisine="italian",
                photo_url="https://img/it.jpg",
                photo_credit="Ann",
                photo_credit_url="https://u/ann",
            )
        )
        s.commit()
    by_name = {c["cuisine"]: c for c in client.get("/cuisines").json()}
    assert by_name["italian"] == {
        "cuisine": "italian",
        "photo_url": "https://img/it.jpg",
        "photo_credit": "Ann",
        "photo_credit_url": "https://u/ann",
    }
    assert by_name["japanese"]["photo_url"] is None


def test_cuisines_ignores_rows_for_unknown_cuisines(
    client: TestClient, temp_engine: Engine
) -> None:
    with Session(temp_engine) as s:
        s.add(
            CuisinePhoto(cuisine="martian", photo_url="u", photo_credit="c", photo_credit_url="v")
        )
        s.commit()
    body = client.get("/cuisines").json()
    assert [c["cuisine"] for c in body] == [c.value for c in Cuisine]
