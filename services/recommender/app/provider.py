"""Lazy, TTL-refreshed provider of the in-memory catalog index."""

import logging
import threading
import time
from collections.abc import Callable

from dish_common import UnavailableError

from app.clients import CatalogClient
from app.index import CatalogIndex

logger = logging.getLogger(__name__)


class IndexProvider:
    """Serves one CatalogIndex.

    The first call loads it (failure raises). After `ttl` a refresh is tried and the index is
    rebuilt only if the snapshot version changed. A failed refresh keeps the old index until it
    is `max_stale` past the last successful load/check, then raises UnavailableError. After a
    failed snapshot call no new call is made for `retry_backoff` seconds (the stale index is
    served, or UnavailableError is raised at once), so a Catalog outage is not hit by every
    request. Only one
    thread refreshes at a time; threads arriving meanwhile serve the current index (if within
    max_stale) instead of waiting on the network call.
    """

    def __init__(
        self,
        client: CatalogClient,
        ttl: float,
        max_stale: float,
        clock: Callable[[], float] = time.monotonic,
        retry_backoff: float = 30.0,
    ) -> None:
        self._client = client
        self._ttl = ttl
        self._max_stale = max_stale
        self._clock = clock
        self._retry_backoff = retry_backoff
        self._retry_at = 0.0  # no snapshot call before this time, after a failed one
        self._lock = threading.Lock()
        # (index, time of last successful load/check); replaced atomically as one tuple.
        self._state: tuple[CatalogIndex, float] | None = None

    def get(self) -> CatalogIndex:
        state = self._state
        if state is None:
            with self._lock:  # first load: nothing to serve, so wait for it
                return self._refresh_locked()
        index, loaded_at = state
        age = self._clock() - loaded_at
        if age <= self._ttl:
            return index
        if self._lock.acquire(blocking=False):
            try:
                return self._refresh_locked()
            finally:
                self._lock.release()
        if age <= self._max_stale:
            return index
        raise UnavailableError("catalog index is too stale")

    def _refresh_locked(self) -> CatalogIndex:
        state = self._state
        if state is not None and self._clock() - state[1] <= self._ttl:
            return state[0]  # another thread refreshed while we waited
        if self._clock() < self._retry_at:
            if state is not None and self._clock() - state[1] <= self._max_stale:
                return state[0]
            raise UnavailableError("catalog is unavailable; retrying shortly")
        try:
            payload = self._client.snapshot()
            if state is not None and payload.get("version") == state[0].version:
                index = state[0]
            else:
                try:
                    index = CatalogIndex.from_snapshot(payload)
                except ValueError:
                    raise UnavailableError("catalog snapshot is unusable") from None
        except UnavailableError as exc:
            self._retry_at = self._clock() + self._retry_backoff
            if state is not None and self._clock() - state[1] <= self._max_stale:
                logger.warning("index refresh failed, serving stale index: %s", exc)
                return state[0]
            raise
        self._retry_at = 0.0
        self._state = (index, self._clock())
        return index
