"""One Unsplash photo per dish type.

The access key only ever travels in the ``Authorization`` header of requests to
``api.unsplash.com``; it is never logged and never part of an exception message.
"""

import logging
import re
from dataclasses import dataclass
from typing import Protocol

import httpx
from dish_common.vocabulary import DishType

log = logging.getLogger(__name__)

SEARCH_URL = "https://api.unsplash.com/search/photos"
UTM = "utm_source=dish_finder&utm_medium=referral"

SEARCH_TERMS: dict[DishType, str] = {
    DishType.pizza: "margherita pizza",
    DishType.pasta: "pasta dish",
    DishType.salad: "fresh salad bowl",
    DishType.soup: "soup bowl",
    DishType.burger: "burger",
    DishType.sandwich: "sandwich",
    DishType.wrap: "burrito wrap",
    DishType.noodles: "ramen noodles",
    DishType.rice_dish: "fried rice",
    DishType.curry: "curry",
    DishType.stew: "meat stew",
    DishType.grilled_meat: "grilled meat",
    DishType.seafood: "seafood plate",
    DishType.dumplings: "dumplings",
    DishType.bread: "flatbread",
    DishType.appetizer: "appetizer plate",
    DishType.dessert: "dessert",
    DishType.breakfast: "breakfast plate",
    DishType.other: "food dish",
}


# Dish types pinned to a hand-picked Unsplash photo (the ID is the last part of the photo URL).
# A pinned photo is used instead of the automatic search; if it cannot be fetched the search runs.
PINNED_PHOTOS: dict[DishType, str] = {DishType.pizza: "RqciGS0ypi0"}

PHOTO_URL = "https://api.unsplash.com/photos"
_PHOTO_ID = re.compile(r"[A-Za-z0-9_-]{6,20}")


def validate_photo_id(photo_id: str) -> str:
    """The ID goes into a URL path, so only a plain token is accepted."""
    if not isinstance(photo_id, str) or not _PHOTO_ID.fullmatch(photo_id):
        raise ValueError("invalid Unsplash photo id")
    return photo_id


@dataclass(frozen=True)
class Photo:
    url: str
    credit: str
    credit_url: str


class PhotoProvider(Protocol):
    rate_limited: bool
    unauthorized: bool

    def photo_for(self, dish_type: DishType) -> Photo | None: ...


class NullPhotoProvider:
    rate_limited = False
    unauthorized = False

    def photo_for(self, dish_type: DishType) -> Photo | None:
        return None


class _Stop(Exception):
    """Unsplash refused us (401/403/429): stop asking for the rest of the run."""


API_HOST = "api.unsplash.com"


def _is_api_url(url: str) -> bool:
    """The key may only be sent to https://api.unsplash.com (never to a URL from a response)."""
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL:
        return False
    return parsed.scheme == "https" and parsed.host == API_HOST and parsed.port is None


def _credit_url(profile: str) -> str:
    return f"{profile}{'&' if '?' in profile else '?'}{UTM}"


def _parse(payload: object) -> tuple[Photo, str]:
    """First search result as a photo and its download_location; raises on any odd field."""
    return _parse_photo(payload["results"][0])  # type: ignore[index]


def _parse_photo(first: object) -> tuple[Photo, str]:
    """Return the photo and its download_location; raises on any missing or odd field."""
    url = first["urls"]["regular"]
    name = first["user"]["name"]
    profile = first["user"]["links"]["html"]
    download = first["links"]["download_location"]
    if not all(isinstance(v, str) and v for v in (url, name, profile, download)):
        raise ValueError("empty field")
    return Photo(url, f"Photo by {name} on Unsplash", _credit_url(profile)), download


class UnsplashProvider:
    def __init__(
        self, access_key: str, http: httpx.Client, *, fallback_to_search: bool = True
    ) -> None:
        self._fallback_to_search = fallback_to_search
        self._headers = {"Authorization": f"Client-ID {access_key}", "Accept-Version": "v1"}
        self._http = http
        self._cache: dict[DishType, Photo | None] = {}
        self.rate_limited = False
        self.unauthorized = False

    @property
    def _stopped(self) -> bool:
        return self.rate_limited or self.unauthorized

    def __repr__(self) -> str:
        return "UnsplashProvider()"

    def close(self) -> None:
        self._http.close()

    def _get(self, url: str, params: dict[str, str] | None = None) -> httpx.Response:
        response = self._http.get(url, params=params, headers=self._headers)
        if response.status_code in (403, 429):
            self.rate_limited = True
            raise _Stop
        if response.status_code == 401:
            self.unauthorized = True
            raise _Stop
        response.raise_for_status()
        return response

    def photo_for(self, dish_type: DishType) -> Photo | None:
        if dish_type in self._cache:
            return self._cache[dish_type]
        if self._stopped:
            return None
        photo = self._fetch(dish_type)
        if not self._stopped:
            self._cache[dish_type] = photo
        return photo

    _FAILURES = (
        httpx.HTTPError,
        httpx.InvalidURL,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
    )

    def _fetch(self, dish_type: DishType) -> Photo | None:
        pinned_id = PINNED_PHOTOS.get(dish_type)
        if pinned_id is not None:
            try:
                photo, download = _parse_photo(
                    self._get(f"{PHOTO_URL}/{validate_photo_id(pinned_id)}").json()
                )
            except _Stop:
                log.warning("unsplash refused the request; no more photo requests this run")
                return None
            except self._FAILURES as exc:
                log.warning(
                    "pinned photo for %s failed (%s); searching instead",
                    dish_type.value,
                    type(exc).__name__,
                )
            else:
                self._ping(download, dish_type)
                return photo
            if self._stopped or not self._fallback_to_search:
                return None
        params = {"query": SEARCH_TERMS[dish_type], "per_page": "1", "orientation": "squarish"}
        try:
            photo, download = _parse(self._get(SEARCH_URL, params).json())
        except _Stop:
            log.warning("unsplash refused the request; no more photo requests this run")
            return None
        except self._FAILURES as exc:
            # only the exception class is logged: messages may echo request details
            log.warning("no photo for %s (%s)", dish_type.value, type(exc).__name__)
            return None
        self._ping(download, dish_type)
        return photo

    def _ping(self, download: str, dish_type: DishType) -> None:
        if not _is_api_url(download):
            log.warning("skipping download ping for %s: unexpected URL", dish_type.value)
            return
        try:
            self._get(download)  # registers the use, required by the Unsplash guidelines
        except _Stop:
            log.warning("unsplash refused the request; no more photo requests this run")
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            log.warning("download ping failed for %s (%s)", dish_type.value, type(exc).__name__)
