import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import SessionEvent, SessionRow
from tests.conftest import GRAPH_DISHES, Api
from tests.helpers import make_snapshot


@pytest.fixture
def gapi(api: Api) -> Api:
    api.fakes.snapshot = make_snapshot(GRAPH_DISHES)
    return api


def _new(api: Api) -> str:
    r = api.client.post("/sessions", json={})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_debug_returns_session_state_and_events(gapi):
    sid = _new(gapi)
    r = gapi.client.post(f"/sessions/{sid}/suggestions", json={})
    assert r.status_code == 200, r.text
    first = [s["id"] for s in r.json()["suggestions"]]
    assert first
    r = gapi.client.post(f"/sessions/{sid}/feedback", json={"dish_id": first[0], "rating": "up"})
    assert r.status_code == 200, r.text

    r = gapi.client.get(f"/sessions/{sid}/debug")
    assert r.status_code == 200, r.text
    body = r.json()
    with Session(gapi.engine) as s:
        row = s.get(SessionRow, uuid.UUID(sid))
        shown = len(row.shown_dish_ids)
    assert body["session_id"] == sid
    assert body["shown_count"] == shown >= len(first)
    assert body["tag_weights"]
    assert [e["type"] for e in body["events"]] == ["suggestions", "feedback", "suggestions"]
    assert set(body["events"][0]) == {"id", "type", "payload", "created_at"}


def test_debug_unknown_session_is_404(gapi):
    r = gapi.client.get(f"/sessions/{uuid.uuid4()}/debug")
    assert r.status_code == 404
    assert r.json()["code"] == "NOT_FOUND"


def _counts(api: Api, sid: str) -> tuple[int, int, dict]:
    with Session(api.engine) as s:
        sessions = s.scalar(select(func.count()).select_from(SessionRow))
        events = s.scalar(select(func.count()).select_from(SessionEvent))
        weights = dict(s.get(SessionRow, uuid.UUID(sid)).tag_weights)
    return sessions, events, weights


def test_debug_is_read_only(gapi):
    sid = _new(gapi)
    first = gapi.client.post(f"/sessions/{sid}/suggestions", json={}).json()["suggestions"]
    gapi.client.post(f"/sessions/{sid}/feedback", json={"dish_id": first[0]["id"], "rating": "up"})
    before = _counts(gapi, sid)
    assert gapi.client.get(f"/sessions/{sid}/debug").status_code == 200
    assert gapi.client.get(f"/sessions/{sid}/debug").status_code == 200
    assert _counts(gapi, sid) == before


def test_debug_limits_to_last_20_events(gapi):
    sid = _new(gapi)
    with Session(gapi.engine) as s:
        rows = [
            SessionEvent(session_id=uuid.UUID(sid), type="relax", payload={"n": i})
            for i in range(25)
        ]
        s.add_all(rows)
        s.commit()
        ids = [r.id for r in rows]
    events = gapi.client.get(f"/sessions/{sid}/debug").json()["events"]
    assert len(events) == 20
    assert events[0]["id"] == ids[5]
    assert [e["id"] for e in events] == sorted(e["id"] for e in events)
