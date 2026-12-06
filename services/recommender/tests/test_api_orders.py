import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import HardPref
from app.models import SessionEvent, SessionRow
from tests.conftest import GRAPH_DISHES, Api, dish
from tests.helpers import make_snapshot

ORDER_DISHES = [
    dish(1, 1, [1.0, 0.0], tags={"cuisine": ["italian"], "ingredient": ["garlic"]}),
    dish(2, 2, [0.9, 0.1], tags={"cuisine": ["thai"], "ingredient": ["peanut"]}),
    dish(3, 3, [0.0, 1.0], tags={"cuisine": ["italian"]}),
    dish(4, 4, [0.1, 0.9], tags={"cuisine": ["thai"]}),
    dish(5, 5, [0.5, 0.5], tags={"cuisine": ["italian"]}),
]


@pytest.fixture
def oapi(api: Api) -> Api:
    api.fakes.snapshot = make_snapshot(ORDER_DISHES)
    return api


def _new(api: Api) -> str:
    r = api.client.post("/sessions", json={})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _row(api: Api, sid: str) -> SessionRow:
    with Session(api.engine) as s:
        return s.get(SessionRow, uuid.UUID(sid))


def _events(api: Api, type_: str | None = None) -> list[SessionEvent]:
    with Session(api.engine) as s:
        events = list(s.scalars(select(SessionEvent).order_by(SessionEvent.id)))
    return [e for e in events if type_ is None or e.type == type_]


def _started(api: Api) -> tuple[str, list[int]]:
    sid = _new(api)
    r = api.client.post(f"/sessions/{sid}/suggestions", json={})
    assert r.status_code == 200, r.text
    first = [s["id"] for s in r.json()["suggestions"]]
    assert first == [1, 2]
    return sid, first


def _order(api: Api, sid: str, dish_id: int, **extra):
    return api.client.post(f"/sessions/{sid}/orders", json={"dish_id": dish_id, **extra})


def _assert_rejected_untouched(api: Api, sid: str, dish_id: int) -> None:
    n = len(_events(api))
    r = _order(api, sid, dish_id)
    assert r.status_code == 400, r.text
    assert api.fakes.orders == []
    assert len(_events(api)) == n


def test_order_happy_path(oapi):
    sid, _ = _started(oapi)
    r = _order(oapi, sid, 1, restaurant_id=99, tags=["evil:tag"])
    assert r.status_code == 201, r.text
    assert r.json() == {"order_id": 1, "dish_id": 1}
    assert len(oapi.fakes.orders) == 1
    order = oapi.fakes.orders[0]
    assert order["dish_id"] == 1 and order["restaurant_id"] == 1
    assert sorted(order["tags"]) == ["cuisine:italian", "ingredient:garlic"]
    assert [e.payload for e in _events(oapi, "order")] == [{"dish_id": 1, "order_id": 1}]


def test_order_unshown_dish_rejected(oapi):
    sid, _ = _started(oapi)
    _assert_rejected_untouched(oapi, sid, 3)


def test_order_unknown_session_404(oapi):
    assert _order(oapi, str(uuid.uuid4()), 1).status_code == 404
    assert oapi.fakes.orders == []


def test_order_dish_banned_after_shown_is_rejected(oapi):
    sid, _ = _started(oapi)
    oapi.fakes.profile.hard_prefs.append(HardPref(type="banned_dish", value="1"))
    _assert_rejected_untouched(oapi, sid, 1)


def test_order_restaurant_banned_after_shown_is_rejected(oapi):
    sid, _ = _started(oapi)
    oapi.fakes.profile.hard_prefs.append(HardPref(type="banned_restaurant", value="1"))
    _assert_rejected_untouched(oapi, sid, 1)


def test_order_hated_ingredient_after_shown_is_rejected(oapi):
    sid, _ = _started(oapi)
    oapi.fakes.profile.hard_prefs.append(HardPref(type="hated_ingredient", value="garlic"))
    _assert_rejected_untouched(oapi, sid, 1)


def test_order_of_shown_unbanned_dish_is_accepted_even_if_session_excludes_its_tags(oapi):
    sid, _ = _started(oapi)
    with Session(oapi.engine) as db:
        row = db.get(SessionRow, uuid.UUID(sid))
        row.excluded_tags = ["cuisine:italian"]
        db.commit()
    assert _order(oapi, sid, 1).status_code == 201
    assert len(oapi.fakes.orders) == 1


def test_order_profile_down_is_503_and_writes_nothing(oapi):
    sid, _ = _started(oapi)
    n = len(_events(oapi))
    oapi.fakes.profile_down = True
    r = _order(oapi, sid, 1)
    assert r.status_code == 503
    assert oapi.fakes.orders == [] and len(_events(oapi)) == n


def test_order_profile_write_down_is_503_and_writes_nothing(oapi):
    sid, _ = _started(oapi)
    n = len(_events(oapi))
    oapi.fakes.profile_write_down = True
    assert _order(oapi, sid, 1).status_code == 503
    assert oapi.fakes.orders == [] and len(_events(oapi)) == n


def test_order_catalog_down_is_503(oapi):
    sid, _ = _started(oapi)
    n = len(_events(oapi))
    oapi.fakes.catalog_down = True
    assert _order(oapi, sid, 1).status_code == 503
    assert oapi.fakes.orders == [] and len(_events(oapi)) == n


def test_relax_clears_session_constraints_but_not_bans(oapi):
    sid, _ = _started(oapi)
    oapi.fakes.profile.hard_prefs.append(HardPref(type="banned_dish", value="5"))
    with Session(oapi.engine) as db:
        row = db.get(SessionRow, uuid.UUID(sid))
        row.required_tags = ["cuisine:italian"]
        row.excluded_tags = ["cuisine:thai"]
        row.preferred_tags = ["cuisine:italian"]
        row.tag_weights = {"a": -1.0, "b": 0.5}
        row.want_vec = [1.0, 0.0]
        db.commit()
    before = _row(oapi, sid)
    shown, want = list(before.shown_dish_ids), list(before.want_vec)
    bans = list(oapi.fakes.profile.hard_prefs)
    calls = list(oapi.fakes.hard_pref_calls)
    r = oapi.client.post(f"/sessions/{sid}/relax")
    assert r.status_code == 200, r.text
    assert r.json()["required_tags"] == [] and r.json()["excluded_tags"] == []
    row = _row(oapi, sid)
    assert row.required_tags == [] and row.excluded_tags == []
    assert row.preferred_tags == ["cuisine:italian"]
    assert row.tag_weights == {"b": 0.5}
    assert list(row.want_vec) == want and list(row.shown_dish_ids) == shown
    assert oapi.fakes.hard_pref_calls == calls
    assert oapi.fakes.profile.hard_prefs == bans
    assert len(_events(oapi, "relax")) == 1


def test_relax_unknown_session_404(oapi):
    assert oapi.client.post(f"/sessions/{uuid.uuid4()}/relax").status_code == 404


def test_relax_then_suggestions_returns_dishes_again(api):
    api.fakes.snapshot = make_snapshot(GRAPH_DISHES)
    r = api.client.post("/sessions", json={"required_tags": ["cuisine:korean"]})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    r = api.client.post(f"/sessions/{sid}/suggestions", json={})
    assert r.json()["exhausted"] is True
    assert api.client.post(f"/sessions/{sid}/relax").status_code == 200
    r = api.client.post(f"/sessions/{sid}/suggestions", json={})
    assert r.json()["exhausted"] is False and r.json()["suggestions"]
