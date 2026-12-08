"""One Unsplash photo per dish type.

The access key only ever travels in the ``Authorization`` header of requests to
``api.unsplash.com``; it is never logged and never part of an exception message.
"""

import logging
import re
from dataclasses import dataclass
from typing import Protocol

import httpx
from dish_common.vocabulary import Cuisine, DishType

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
PINNED_PHOTOS: dict[DishType, str] = {
    DishType.pizza: "iKm08jvdtxY",
    DishType.pasta: "WdXC7JrxKzI",
    DishType.salad: "LlvSGfe0oSQ",
    DishType.soup: "A9yU-38cNS8",
    DishType.burger: "uhgJYtrO3fY",
    DishType.sandwich: "q1FUKu97SIU",
    DishType.wrap: "qYtfN2109Wg",
    DishType.noodles: "nk_TmYfS24I",
    DishType.rice_dish: "GvHnd_43K3k",
    DishType.curry: "vl2y3qoKq3E",
    DishType.stew: "t8O4k-aXfak",
    DishType.grilled_meat: "lOaXEG1tVUM",
    DishType.seafood: "qft0cj-wdF0",
    DishType.dumplings: "ZHIw2V-3U7s",
    DishType.bread: "WrE3ruckrwI",
    DishType.appetizer: "u2r4Z0H0kSw",
    DishType.dessert: "ycsVBakvvOo",
    DishType.breakfast: "65MgQCCVaHE",
    DishType.other: "M26qaJz-4FE",
}

CUISINE_SEARCH_TERMS: dict[Cuisine, str] = {c: f"{c.value} food" for c in Cuisine}
CUISINE_SEARCH_TERMS[Cuisine.american] = "american diner food"
CUISINE_SEARCH_TERMS[Cuisine.israeli] = "israeli food hummus"
CUISINE_SEARCH_TERMS[Cuisine.georgian] = "georgian food"
CUISINE_SEARCH_TERMS[Cuisine.lebanese] = "mezze"
CUISINE_SEARCH_TERMS[Cuisine.japanese] = "sushi"

# Cuisines pinned to a hand-picked Unsplash photo (same rules as PINNED_PHOTOS).
PINNED_CUISINE_PHOTOS: dict[Cuisine, str] = {
    Cuisine.mexican: "5mpht0M5H0E",
    Cuisine.indian: "sqcH2q7lkvo",
    Cuisine.chinese: "g7ue2JBhDro",
    Cuisine.israeli: "ix3nciw0FsA",
    Cuisine.thai: "EDoy1yjPLV0",
    Cuisine.american: "DcjbDVkleqQ",
    Cuisine.persian: "5Bof9geg6YQ",
    Cuisine.turkish: "ASu5R2cd25E",
    Cuisine.italian: "R_-17QeZi6U",
    Cuisine.georgian: "80V5l40ea4w",
    Cuisine.peruvian: "XUAgHoLf4us",
    Cuisine.ethiopian: "XVpq1Bv22LE",
    Cuisine.japanese: "JOrbcA2N6sE",
    Cuisine.greek: "Dk4RNTHXlAA",
    Cuisine.lebanese: "keVFH_AS4jc",
    Cuisine.spanish: "WWtbDSXmjz0",
    Cuisine.korean: "SbHulgzS_eo",
    Cuisine.french: "R02KgL5Ti3Y",
    Cuisine.vietnamese: "0BhsN70JVA8",
    Cuisine.moroccan: "q11NM0cFFzY",
}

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
        self._cache: dict[str, Photo | None] = {}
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
        return self.photo_for_query(
            dish_type.value, SEARCH_TERMS[dish_type], PINNED_PHOTOS.get(dish_type)
        )

    def photo_for_query(self, key: str, query: str, pinned_id: str | None = None) -> Photo | None:
        """One photo for ``key`` (cached): the pinned photo if given, else the first search hit."""
        if key in self._cache:
            return self._cache[key]
        if self._stopped:
            return None
        photo = self._fetch(key, query, pinned_id)
        if not self._stopped:
            self._cache[key] = photo
        return photo

    _FAILURES = (
        httpx.HTTPError,
        httpx.InvalidURL,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
    )

    def _fetch(self, key: str, query: str, pinned_id: str | None) -> Photo | None:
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
                    key,
                    type(exc).__name__,
                )
            else:
                self._ping(download, key)
                return photo
            if self._stopped or not self._fallback_to_search:
                return None
        params = {"query": query, "per_page": "1", "orientation": "squarish"}
        try:
            photo, download = _parse(self._get(SEARCH_URL, params).json())
        except _Stop:
            log.warning("unsplash refused the request; no more photo requests this run")
            return None
        except self._FAILURES as exc:
            # only the exception class is logged: messages may echo request details
            log.warning("no photo for %s (%s)", key, type(exc).__name__)
            return None
        self._ping(download, key)
        return photo

    def _ping(self, download: str, key: str) -> None:
        if not _is_api_url(download):
            log.warning("skipping download ping for %s: unexpected URL", key)
            return
        try:
            self._get(download)  # registers the use, required by the Unsplash guidelines
        except _Stop:
            log.warning("unsplash refused the request; no more photo requests this run")
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            log.warning("download ping failed for %s (%s)", key, type(exc).__name__)
