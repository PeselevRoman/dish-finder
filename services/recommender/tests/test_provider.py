import threading

import pytest
from dish_common import UnavailableError

from app.provider import IndexProvider
from tests.helpers import make_snapshot


def snap(version="v1"):
    return make_snapshot([{"id": 1, "restaurant_id": 1, "embedding": [1.0, 0.0]}], version=version)


class FakeClient:
    def __init__(self, results):
        self.results = list(results)
        self.calls = 0

    def snapshot(self):
        self.calls += 1
        r = self.results.pop(0) if len(self.results) > 1 else self.results[0]
        if isinstance(r, Exception):
            raise r
        return r


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def make(results, ttl=10, max_stale=30, retry_backoff=0.0):
    clock = Clock()
    client = FakeClient(results)
    return (
        IndexProvider(client, ttl, max_stale, clock=clock, retry_backoff=retry_backoff),
        client,
        clock,
    )


def test_lazy_first_load_and_cache_within_ttl():
    p, client, clock = make([snap()])
    assert client.calls == 0
    a = p.get()
    clock.t = 10
    assert p.get() is a
    assert client.calls == 1


def test_unchanged_version_keeps_object_and_resets_timer():
    p, client, clock = make([snap("v1")])
    a = p.get()
    clock.t = 11
    assert p.get() is a
    assert client.calls == 2
    clock.t = 20  # within ttl of the successful check at 11
    assert p.get() is a
    assert client.calls == 2


def test_changed_version_swaps():
    p, _, clock = make([snap("v1"), snap("v2")])
    a = p.get()
    clock.t = 11
    b = p.get()
    assert b is not a
    assert b.version == "v2"


def test_refresh_failure_within_max_stale_serves_old():
    p, _, clock = make([snap(), UnavailableError("down")])
    a = p.get()
    clock.t = 30
    assert p.get() is a


def test_refresh_failure_beyond_max_stale_raises():
    p, _, clock = make([snap(), UnavailableError("down")])
    p.get()
    clock.t = 31
    with pytest.raises(UnavailableError):
        p.get()


def test_stale_measured_from_last_success():
    p, _, clock = make([snap(), snap(), UnavailableError("down")])
    p.get()
    clock.t = 20
    p.get()  # successful unchanged check at 20
    clock.t = 45  # 25 since success, 45 since load
    assert p.get() is not None
    clock.t = 51
    with pytest.raises(UnavailableError):
        p.get()


def test_first_load_failure_raises_then_recovers():
    p, _, _ = make([UnavailableError("down"), snap()])
    with pytest.raises(UnavailableError):
        p.get()
    assert p.get().version == "v1"


def test_malformed_snapshot_first_load_unavailable():
    p, _, _ = make([{"version": "v1"}])
    with pytest.raises(UnavailableError):
        p.get()


def test_malformed_refresh_keeps_old_index():
    p, _, clock = make([snap("v1"), {"version": "v2"}])
    a = p.get()
    clock.t = 11
    assert p.get() is a


def test_concurrent_arrival_during_refresh_serves_current():
    p, client, clock = make([snap()])
    a = p.get()
    clock.t = 11
    inside = threading.Event()
    release = threading.Event()
    orig = client.snapshot

    def slow():
        inside.set()
        release.wait(5)
        return orig()

    client.snapshot = slow
    t = threading.Thread(target=p.get)
    t.start()
    assert inside.wait(5)
    assert p.get() is a  # does not queue behind the refresh
    release.set()
    t.join()


def test_failed_refresh_is_not_retried_within_backoff():
    p, client, clock = make(
        [snap(), UnavailableError("down"), snap()], max_stale=100, retry_backoff=30
    )
    a = p.get()
    clock.t = 11
    assert p.get() is a  # refresh fails (call 2), old index served
    assert client.calls == 2
    for t in (12, 25, 40):
        clock.t = t
        assert p.get() is a
    assert client.calls == 2
    clock.t = 42  # 31 s after the failure
    p.get()
    assert client.calls == 3


def test_first_load_failure_fails_fast_during_backoff():
    p, client, clock = make([UnavailableError("down"), snap()], retry_backoff=30)
    with pytest.raises(UnavailableError):
        p.get()
    clock.t = 1
    with pytest.raises(UnavailableError):
        p.get()
    assert client.calls == 1
    clock.t = 31
    assert p.get().version == "v1"
    assert client.calls == 2


def test_beyond_max_stale_in_backoff_raises_without_a_call():
    p, client, clock = make([snap(), UnavailableError("down")], max_stale=30, retry_backoff=60)
    p.get()
    clock.t = 11
    p.get()  # failure at 11, next try at 71
    clock.t = 40  # older than max_stale
    with pytest.raises(UnavailableError):
        p.get()
    assert client.calls == 2


def test_success_clears_backoff():
    p, client, clock = make(
        [snap("v1"), UnavailableError("down"), snap("v2")], max_stale=100, retry_backoff=30
    )
    p.get()
    clock.t = 11
    p.get()  # fail
    clock.t = 45
    assert p.get().version == "v2"  # retried after the backoff, succeeded
    clock.t = 56  # ttl passed again: a new check is allowed at once
    p.get()
    assert client.calls == 4
