"""Synchronous HTTP clients for Catalog and Profile. Every failure is UnavailableError."""

import logging

import httpx
from dish_common import UnavailableError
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


def _get_json(
    base_url: str, path: str, timeout: float, transport: httpx.BaseTransport | None, what: str
) -> object:
    try:
        with httpx.Client(base_url=base_url, timeout=timeout, transport=transport) as http:
            response = http.get(path)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, httpx.InvalidURL, httpx.StreamError, ValueError) as exc:
        # Fixed message with the class name only: no URLs, no response bodies.
        logger.warning("%s request failed: %s", what, type(exc).__name__)
        raise UnavailableError(f"{what} is unavailable") from None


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
