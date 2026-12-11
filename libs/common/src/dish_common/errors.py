"""RFC 9457 problem+json errors with stable codes (NFR7)."""

import logging
from enum import StrEnum
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException as StarletteHTTPException

PROBLEM_JSON = "application/problem+json"

logger = logging.getLogger(__name__)


class ErrorCode(StrEnum):
    VALIDATION = "VALIDATION"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT = "CONFLICT"
    UNAVAILABLE = "UNAVAILABLE"
    # Not in the spec's list: used only for unhandled server errors (HTTP 500).
    INTERNAL = "INTERNAL"


class DomainError(Exception):
    """Base class for errors raised by service code. Rendered as problem+json."""

    status_code: int = 400
    code: ErrorCode = ErrorCode.VALIDATION
    title: str = "Invalid request"

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class NotFoundError(DomainError):
    status_code = 404
    code = ErrorCode.NOT_FOUND
    title = "Not found"


class ConflictError(DomainError):
    status_code = 409
    code = ErrorCode.CONFLICT
    title = "Conflict"


class UnavailableError(DomainError):
    status_code = 503
    code = ErrorCode.UNAVAILABLE
    title = "Service unavailable"


def _problem(
    request: Request, status: int, code: ErrorCode, title: str, detail: str
) -> JSONResponse:
    body = {
        "type": f"urn:dishfinder:problem:{code.value.lower()}",
        "title": title,
        "status": status,
        "detail": detail,
        "instance": request.url.path,
        "code": code.value,
    }
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON)


def _phrase(status: int) -> str:
    try:
        return HTTPStatus(status).phrase
    except ValueError:
        return "HTTP error"


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain_error(request: Request, exc: DomainError) -> JSONResponse:
        return _problem(request, exc.status_code, exc.code, exc.title, exc.detail)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        detail = "; ".join(
            f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in exc.errors()
        )
        return _problem(request, 422, ErrorCode.VALIDATION, "Validation failed", detail)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        mapping = {
            404: ErrorCode.NOT_FOUND,
            409: ErrorCode.CONFLICT,
            503: ErrorCode.UNAVAILABLE,
        }
        if exc.status_code in mapping:
            code = mapping[exc.status_code]
        elif exc.status_code >= 500:
            code = ErrorCode.INTERNAL
        else:
            code = ErrorCode.VALIDATION
        return _problem(request, exc.status_code, code, _phrase(exc.status_code), str(exc.detail))

    @app.exception_handler(OperationalError)
    @app.exception_handler(InterfaceError)
    @app.exception_handler(PoolTimeoutError)
    async def _database_unavailable(request: Request, exc: Exception) -> JSONResponse:
        # The message can hold a host name or a user name, so it is logged and never returned.
        logger.exception("database unavailable on %s", request.url.path)
        return _problem(
            request,
            503,
            ErrorCode.UNAVAILABLE,
            "Service unavailable",
            "The database is unavailable.",
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error on %s", request.url.path)
        return _problem(
            request,
            500,
            ErrorCode.INTERNAL,
            "Internal server error",
            "An unexpected error occurred.",
        )
