import sqlalchemy.exc
from fastapi import FastAPI
from fastapi.testclient import TestClient

from dish_common import ConflictError, NotFoundError, UnavailableError, create_app


def _app_with_routes() -> FastAPI:
    app = create_app("test")

    @app.get("/missing")
    def missing() -> None:
        raise NotFoundError("dish 42 does not exist")

    @app.get("/conflict")
    def conflict() -> None:
        raise ConflictError("already exists")

    @app.get("/down")
    def down() -> None:
        raise UnavailableError("profile service unreachable")

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("secret internal detail")

    @app.get("/db-down")
    def db_down() -> None:
        raise sqlalchemy.exc.OperationalError(
            "SELECT 1", {}, Exception("connection to rds-host.internal refused")
        )

    @app.get("/db-pool")
    def db_pool() -> None:
        raise sqlalchemy.exc.TimeoutError()

    @app.get("/db-bug")
    def db_bug() -> None:
        raise sqlalchemy.exc.ProgrammingError("x", {}, Exception("bad sql"))

    @app.get("/db-interface")
    def db_interface() -> None:
        raise sqlalchemy.exc.InterfaceError("SELECT 1", {}, Exception("driver connection lost"))

    @app.get("/number/{value}")
    def number(value: int) -> int:
        return value

    return app


def _client() -> TestClient:
    return TestClient(_app_with_routes(), raise_server_exceptions=False)


def _assert_problem(response, status: int, code: str) -> dict:
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["status"] == status
    assert body["code"] == code
    assert body["type"].startswith("urn:dishfinder:problem:")
    assert body["instance"] == response.request.url.path
    return body


def test_not_found_domain_error() -> None:
    body = _assert_problem(_client().get("/missing"), 404, "NOT_FOUND")
    assert body["detail"] == "dish 42 does not exist"


def test_conflict_domain_error() -> None:
    _assert_problem(_client().get("/conflict"), 409, "CONFLICT")


def test_unavailable_domain_error() -> None:
    _assert_problem(_client().get("/down"), 503, "UNAVAILABLE")


def test_unknown_route_is_not_found_problem() -> None:
    _assert_problem(_client().get("/nope"), 404, "NOT_FOUND")


def test_validation_error_is_problem() -> None:
    body = _assert_problem(_client().get("/number/abc"), 422, "VALIDATION")
    assert "value" in body["detail"]


def test_unhandled_error_hides_internal_detail() -> None:
    response = _client().get("/boom")
    body = _assert_problem(response, 500, "INTERNAL")
    assert "secret internal detail" not in response.text
    assert body["detail"] == "An unexpected error occurred."


def test_database_connection_error_is_503_unavailable() -> None:
    response = _client().get("/db-down")
    body = _assert_problem(response, 503, "UNAVAILABLE")
    assert body["detail"] == "The database is unavailable."
    assert "rds-host" not in response.text


def test_interface_error_is_503_without_details() -> None:
    response = _client().get("/db-interface")
    body = _assert_problem(response, 503, "UNAVAILABLE")
    assert body["detail"] == "The database is unavailable."
    assert "driver connection lost" not in response.text


def test_pool_timeout_is_503() -> None:
    _assert_problem(_client().get("/db-pool"), 503, "UNAVAILABLE")


def test_other_database_errors_stay_500() -> None:
    _assert_problem(_client().get("/db-bug"), 500, "INTERNAL")
