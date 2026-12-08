"""Synchronous HTTP clients for Catalog and Profile. Every failure is UnavailableError."""

import logging

import httpx
from dish_common import NotFoundError, UnavailableError
from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)


class HardPref(BaseModel):
    type: str
    value: str


class Preferable(BaseModel):
    type: str
    value: str
    weight: float


class ProfileData(BaseModel):
    favorites: list[int]
    hard_prefs: list[HardPref]
    preferables: list[Preferable]
    favorite_cuisines: list[str] = []


def _request_json(
    method: str,
    base_url: str,
    path: str,
    timeout: float,
    transport: httpx.BaseTransport | None,
    what: str,
    json: object = None,
    ok_statuses: tuple[int, ...] = (),
) -> tuple[int, object]:
    """Returns (status, body). A status in ok_statuses returns (status, None) without parsing."""
    try:
        with httpx.Client(base_url=base_url, timeout=timeout, transport=transport) as http:
            response = http.request(method, path, json=json)
        if response.status_code in ok_statuses:
            return response.status_code, None
        response.raise_for_status()
        return response.status_code, response.json()
    except (httpx.HTTPError, httpx.InvalidURL, httpx.StreamError, ValueError) as exc:
        # Fixed message with the class name only: no URLs, no response bodies.
        logger.warning("%s request failed: %s", what, type(exc).__name__)
        raise UnavailableError(f"{what} is unavailable") from None


def _get_json(
    base_url: str, path: str, timeout: float, transport: httpx.BaseTransport | None, what: str
) -> object:
    return _request_json("GET", base_url, path, timeout, transport, what)[1]


class CanonicalDish(BaseModel):
    id: int
    restaurant_id: int
    tags: dict[str, list[str]]


class CatalogClient:
    def __init__(
        self, base_url: str, timeout: float, transport: httpx.BaseTransport | None = None
    ) -> None:
        self._base_url = base_url
        self._timeout = timeout
        self._transport = transport

    def snapshot(self) -> dict:
        body = _get_json(self._base_url, "/snapshot", self._timeout, self._transport, "catalog")
        if not isinstance(body, dict):
            raise UnavailableError("catalog returned an unexpected response")
        return body

    def dish(self, dish_id: int) -> CanonicalDish:
        status, body = _request_json(
            "GET",
            self._base_url,
            f"/dishes/{dish_id}",
            self._timeout,
            self._transport,
            "catalog",
            ok_statuses=(404,),
        )
        if status == 404:
            raise NotFoundError("dish not found")
        try:
            return CanonicalDish.model_validate(body)
        except ValidationError:
            raise UnavailableError("catalog returned an unexpected response") from None


class ProfileClient:
    def __init__(
        self, base_url: str, timeout: float, transport: httpx.BaseTransport | None = None
    ) -> None:
        self._base_url = base_url
        self._timeout = timeout
        self._transport = transport

    def profile(self) -> ProfileData:
        body = _get_json(self._base_url, "/profile", self._timeout, self._transport, "profile")
        try:
            return ProfileData.model_validate(body)
        except ValidationError:
            raise UnavailableError("profile returned an unexpected response") from None

    def add_hard_pref(self, type: str, value: str, source: str = "feedback") -> None:
        # 409 means the ban already exists, which is the state we want.
        _request_json(
            "POST",
            self._base_url,
            "/profile/hard-prefs",
            self._timeout,
            self._transport,
            "profile",
            json={"type": type, "value": value, "source": source},
            ok_statuses=(409,),
        )

    def nudge(self, nudges: list[tuple[str, float]]) -> None:
        _request_json(
            "POST",
            self._base_url,
            "/profile/nudges",
            self._timeout,
            self._transport,
            "profile",
            json={"tags": [{"tag": t, "delta": d} for t, d in nudges]},
            ok_statuses=(204,),
        )

    def create_order(self, dish_id: int, restaurant_id: int, tags: list[str]) -> int:
        _, body = _request_json(
            "POST",
            self._base_url,
            "/profile/orders",
            self._timeout,
            self._transport,
            "profile",
            json={"dish_id": dish_id, "restaurant_id": restaurant_id, "tags": tags},
        )
        order_id = body.get("id") if isinstance(body, dict) else None
        if not isinstance(order_id, int) or isinstance(order_id, bool):
            raise UnavailableError("profile returned an unexpected response")
        return order_id
