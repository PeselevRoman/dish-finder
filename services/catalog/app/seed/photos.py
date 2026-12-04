"""One Unsplash photo per dish type.

The access key only ever travels in the ``Authorization`` header of requests to
``api.unsplash.com``; it is never logged and never part of an exception message.
"""

import logging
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


@dataclass(frozen=True)
class Photo:
    url: str
    credit: str
    credit_url: str


class PhotoProvider(Protocol):
    rate_limited: bool

    def photo_for(self, dish_type: DishType) -> Photo | None: ...


class NullPhotoProvider:
    rate_limited = False

    def photo_for(self, dish_type: DishType) -> Photo | None:
        return None


class _RateLimited(Exception):
    pass


def _credit_url(profile: str) -> str:
    return f"{profile}{'&' if '?' in profile else '?'}{UTM}"


def _parse(payload: object) -> tuple[Photo, str]:
    """Return the photo and its download_location; raises on any missing or odd field."""
    first = payload["results"][0]  # type: ignore[index]
    url = first["urls"]["regular"]
    name = first["user"]["name"]
    profile = first["user"]["links"]["html"]
    download = first["links"]["download_location"]
    if not all(isinstance(v, str) and v for v in (url, name, profile, download)):
        raise ValueError("empty field")
    return Photo(url, f"Photo by {name} on Unsplash", _credit_url(profile)), download


class UnsplashProvider:
    def __init__(self, access_key: str, http: httpx.Client) -> None:
        self._headers = {"Authorization": f"Client-ID {access_key}", "Accept-Version": "v1"}
        self._http = http
        self._cache: dict[DishType, Photo | None] = {}
        self.rate_limited = False

    def __repr__(self) -> str:
        return "UnsplashProvider()"

    def _get(self, url: str, params: dict[str, str] | None = None) -> httpx.Response:
        response = self._http.get(url, params=params, headers=self._headers)
        if response.status_code in (403, 429):
            self.rate_limited = True
            raise _RateLimited
        response.raise_for_status()
        return response

    def photo_for(self, dish_type: DishType) -> Photo | None:
        if dish_type in self._cache:
            return self._cache[dish_type]
        if self.rate_limited:
            return None
        photo = self._fetch(dish_type)
        if not self.rate_limited:
            self._cache[dish_type] = photo
        return photo

    def _fetch(self, dish_type: DishType) -> Photo | None:
        params = {"query": SEARCH_TERMS[dish_type], "per_page": "1", "orientation": "squarish"}
        try:
            photo, download = _parse(self._get(SEARCH_URL, params).json())
        except _RateLimited:
            log.warning("unsplash rate limited; no more photo requests this run")
            return None
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            # only the exception class is logged: messages may echo request details
            log.warning("no photo for %s (%s)", dish_type.value, type(exc).__name__)
            return None
        try:
            self._get(download)  # registers the use, required by the Unsplash guidelines
        except _RateLimited:
            log.warning("unsplash rate limited; no more photo requests this run")
        except httpx.HTTPError as exc:
            log.warning("download ping failed for %s (%s)", dish_type.value, type(exc).__name__)
        return photo
