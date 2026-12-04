from fastapi.testclient import TestClient

from dish_common import create_app


def test_health_reports_service_name() -> None:
    with TestClient(create_app("profile")) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "profile"}
