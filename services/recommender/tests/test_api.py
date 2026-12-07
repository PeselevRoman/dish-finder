import uuid

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.agent.graph import AgentDeps, AgentRunner
from app.clients import CatalogClient, HardPref, ProfileClient, ProfileData
from app.deps import get_agent_runner, get_index_provider, get_profile_client
from app.models import SessionEvent, SessionRow
from app.provider import IndexProvider
from app.tracing import NoopTracer
from tests.conftest import Api, dish
from tests.helpers import make_snapshot


def _new(api: Api, **body) -> str:
    response = api.client.post("/sessions", json=body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _suggest(api: Api, sid: str) -> dict:
    response = api.client.post(f"/sessions/{sid}/suggestions")
    assert response.status_code == 200, response.text
    return response.json()


def _row(api: Api, sid: str) -> SessionRow:
    with Session(api.engine) as s:
        return s.get(SessionRow, uuid.UUID(sid))


def _events(api: Api) -> int:
    with Session(api.engine) as s:
        return s.scalar(select(func.count()).select_from(SessionEvent))


def _lock_nowait(conn, sid: str):
    stmt = select(SessionRow.id).where(SessionRow.id == uuid.UUID(sid)).with_for_update(nowait=True)
    return conn.execute(stmt).scalar_one()


def _assert_row_lock_free(api: Api, sid: str) -> None:
    with api.engine.connect() as conn:
        assert _lock_nowait(conn, sid) == uuid.UUID(sid)


def _problem(response, status: int, code: str) -> None:
    assert response.status_code == status, response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == code


def test_create_session_returns_201_and_stores_tags(api):
    response = api.client.post(
        "/sessions",
        json={
            "required_tags": ["cuisine:italian"],
            "excluded_tags": ["cuisine:thai"],
            "preferred_tags": ["dish_type:pizza"],
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "active"
    assert body["required_tags"] == ["cuisine:italian"]
    assert body["excluded_tags"] == ["cuisine:thai"]
    assert body["preferred_tags"] == ["dish_type:pizza"]
    row = _row(api, body["id"])
    assert row.required_tags == ["cuisine:italian"]
    assert row.shown_dish_ids == []
    assert row.want_vec is None


def test_favorites_store_want_vec_as_floats(api):
    api.fakes.profile = ProfileData(favorites=[1], hard_prefs=[], preferables=[])
    row = _row(api, _new(api))
    assert row.want_vec == pytest.approx([1.0, 0.0])


def test_favorite_cuisines_only_sets_want_vec(api):
    api.fakes.profile = ProfileData(
        favorites=[], hard_prefs=[], preferables=[], favorite_cuisines=["thai"]
    )
    row = _row(api, _new(api))
    assert row.want_vec == pytest.approx([0.5**0.5, 0.5**0.5])


def test_tag_outside_vocabulary_is_validation_error(api):
    response = api.client.post("/sessions", json={"required_tags": ["cuisine:martian"]})
    _problem(response, 422, "VALIDATION")


def test_tag_in_required_and_excluded_is_validation_error(api):
    response = api.client.post(
        "/sessions",
        json={"required_tags": ["cuisine:italian"], "excluded_tags": ["cuisine:italian"]},
    )
    _problem(response, 422, "VALIDATION")


def test_unknown_session_is_not_found(api):
    response = api.client.post(f"/sessions/{uuid.uuid4()}/suggestions")
    _problem(response, 404, "NOT_FOUND")


def test_non_uuid_session_id_is_validation_error(api):
    _problem(api.client.post("/sessions/not-a-uuid/suggestions"), 422, "VALIDATION")


def test_first_set_has_two_and_later_sets_three(api):
    sid = _new(api)
    first = _suggest(api, sid)
    assert len(first["suggestions"]) == 2
    assert first["exhausted"] is False
    second = _suggest(api, sid)
    assert len(second["suggestions"]) == 3
    item = first["suggestions"][0]
    assert set(item) == {
        "id",
        "name",
        "restaurant_id",
        "restaurant_name",
        "price",
        "description",
        "tags",
        "reason",
        "score",
    }
    assert isinstance(item["score"], float)
    assert item["tags"]["cuisine"]
    assert item["reason"]


def test_no_dish_repeats_across_calls_until_exhausted(api):
    sid = _new(api)
    seen: list[int] = []
    for _ in range(10):
        body = _suggest(api, sid)
        if body["exhausted"]:
            assert body["suggestions"] == []
            assert body["message"] == (
                "No more dishes match right now. You can relax this session's preferences to see more."
            )
            break
        seen += [s["id"] for s in body["suggestions"]]
    else:
        pytest.fail("never exhausted")
    assert len(seen) == len(set(seen)) == 5
    assert sorted(_row(api, sid).shown_dish_ids) == sorted(seen)


def test_banned_dish_added_in_profile_applies_on_the_next_call(api):
    sid = _new(api)
    first = {s["id"] for s in _suggest(api, sid)["suggestions"]}
    remaining = {1, 2, 3, 4, 5} - first
    banned = min(remaining)
    api.fakes.profile = ProfileData(
        favorites=[], hard_prefs=[HardPref(type="banned_dish", value=str(banned))], preferables=[]
    )
    ids = {s["id"] for s in _suggest(api, sid)["suggestions"]}
    assert banned not in ids
    assert ids == remaining - {banned}


def test_session_excluded_and_required_tags_are_respected(api):
    sid = _new(api, required_tags=["cuisine:italian"], excluded_tags=["cuisine:thai"])
    ids = {s["id"] for s in _suggest(api, sid)["suggestions"]}
    ids |= {s["id"] for s in _suggest(api, sid)["suggestions"]}
    assert ids == {1, 3, 5}


def test_empty_catalog_is_exhausted_not_an_error(api):
    api.fakes.snapshot = make_snapshot([])
    sid = _new(api)
    body = _suggest(api, sid)
    assert body["exhausted"] is True
    assert body["suggestions"] == []
    assert _events(api) == 0


def test_profile_down_is_503_unavailable(api):
    sid = _new(api)
    api.fakes.profile_down = True
    _problem(api.client.post(f"/sessions/{sid}/suggestions"), 503, "UNAVAILABLE")
    assert _row(api, sid).shown_dish_ids == []
    assert _events(api) == 0
    _problem(api.client.post("/sessions", json={}), 503, "UNAVAILABLE")
    with Session(api.engine) as s:
        assert s.scalar(select(func.count()).select_from(SessionRow)) == 1


@pytest.mark.parametrize(
    "bad",
    [
        HardPref(type="banned_dish", value="not-a-number"),
        HardPref(type="banned_restaurant", value="not-a-number"),
        HardPref(type="banned_cuisine", value="thai"),
    ],
)
def test_unusable_exclusion_in_profile_is_503_and_writes_nothing(api, bad):
    sid = _new(api)
    api.fakes.profile = ProfileData(favorites=[], hard_prefs=[bad], preferables=[])
    response = api.client.post(f"/sessions/{sid}/suggestions")
    _problem(response, 503, "UNAVAILABLE")
    assert "not-a-number" not in response.text
    assert _row(api, sid).shown_dish_ids == []
    assert _events(api) == 0


def test_catalog_down_is_503_unavailable(api):
    api.fakes.catalog_down = True
    _problem(api.client.post("/sessions", json={}), 503, "UNAVAILABLE")
    with Session(api.engine) as s:
        assert s.scalar(select(func.count()).select_from(SessionRow)) == 0


def test_catalog_down_on_suggestions_writes_nothing(api):
    sid = uuid.uuid4()
    with Session(api.engine) as s:
        s.add(SessionRow(id=sid, user_id=1, shown_dish_ids=[]))
        s.commit()
    api.fakes.catalog_down = True
    _problem(api.client.post(f"/sessions/{sid}/suggestions"), 503, "UNAVAILABLE")
    assert _row(api, str(sid)).shown_dish_ids == []
    assert _events(api) == 0


def test_failure_after_row_lock_rolls_back_everything(api, monkeypatch):
    sid = _new(api)
    _suggest(api, sid)
    before = _row(api, sid).shown_dish_ids
    events = _events(api)

    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr("app.agent.graph.pick_suggestions", boom)
    with pytest.raises(RuntimeError):
        api.client.post(f"/sessions/{sid}/suggestions")
    assert _row(api, sid).shown_dish_ids == before
    assert _events(api) == events
    _assert_row_lock_free(api, sid)  # the row lock was released
    monkeypatch.undo()
    assert len(_suggest(api, sid)["suggestions"]) == 3


def test_row_lock_check_detects_a_held_lock(api):
    sid = _new(api)
    with api.engine.connect() as holder:
        _lock_nowait(holder, sid)
        with api.engine.connect() as other, pytest.raises(OperationalError):
            _lock_nowait(other, sid)
    _assert_row_lock_free(api, sid)


def test_one_event_written_per_nonempty_set(api):
    sid = _new(api)
    first = _suggest(api, sid)
    second = _suggest(api, sid)
    while not _suggest(api, sid)["exhausted"]:
        pass
    with Session(api.engine) as s:
        events = s.scalars(select(SessionEvent).order_by(SessionEvent.id)).all()
    assert len(events) == 2
    assert all(e.type == "suggestions" for e in events)
    assert events[0].payload == {
        "dish_ids": [x["id"] for x in first["suggestions"]],
        "source": "fallback",
    }
    assert events[1].payload == {
        "dish_ids": [x["id"] for x in second["suggestions"]],
        "source": "fallback",
    }


def test_one_dish_per_restaurant_in_a_set(api):
    api.fakes.snapshot = make_snapshot(
        [
            dish(i, 1 if i < 4 else i, [1.0, 0.1 * i], tags={"cuisine": ["thai"]})
            for i in range(1, 6)
        ]
    )
    ids = [s["restaurant_id"] for s in _suggest(api, _new(api))["suggestions"]]
    assert len(ids) == len(set(ids))


def test_sets_reach_the_minimum_size_with_one_restaurant(api):
    api.fakes.snapshot = make_snapshot(
        [dish(i, 1, [1.0, 0.1 * i], tags={"cuisine": ["thai"]}) for i in range(1, 7)]
    )
    sid = _new(api)
    sets = [_suggest(api, sid) for _ in range(4)]
    assert [len(b["suggestions"]) for b in sets] == [2, 3, 1, 0]
    assert [b["exhausted"] for b in sets] == [False, False, False, True]
    ids = [s["id"] for b in sets for s in b["suggestions"]]
    assert len(ids) == len(set(ids)) == 6
    assert {s["restaurant_id"] for b in sets for s in b["suggestions"]} == {1}


def test_single_eligible_dish_is_returned_not_exhausted(api):
    api.fakes.snapshot = make_snapshot([dish(1, 1, [1.0, 0.0], tags={"cuisine": ["thai"]})])
    sid = _new(api)
    first = _suggest(api, sid)
    assert [s["id"] for s in first["suggestions"]] == [1]
    assert first["exhausted"] is False
    assert _suggest(api, sid)["exhausted"] is True


def test_full_path_over_real_clients_and_mock_transport(api):
    snapshot = make_snapshot(
        [dish(i, i, [1.0, 0.1 * i], tags={"cuisine": ["italian"]}, price=12.5) for i in range(1, 5)]
    )
    profile = {
        "favorites": [1],
        "hard_prefs": [
            {"id": 1, "type": "banned_dish", "value": "2", "source": "onboarding"},
        ],
        "preferables": [{"id": 1, "type": "tag", "value": "cuisine:italian", "weight": 1.0}],
    }
    seen = []

    def catalog(request):
        seen.append(("catalog", request.url.path))
        return httpx.Response(200, json=snapshot)

    def profile_handler(request):
        seen.append(("profile", request.url.path))
        return httpx.Response(200, json=profile)

    provider = IndexProvider(
        CatalogClient("http://catalog.test", 1.0, httpx.MockTransport(catalog)), 1000.0, 2000.0
    )
    profile_client = ProfileClient("http://profile.test", 1.0, httpx.MockTransport(profile_handler))
    overrides = api.client.app.dependency_overrides
    overrides[get_index_provider] = lambda: provider
    overrides[get_profile_client] = lambda: profile_client
    runner = AgentRunner(AgentDeps(provider, profile_client, None, None, NoopTracer()))
    overrides[get_agent_runner] = lambda: runner

    body = _suggest(api, _new(api))
    ids = [s["id"] for s in body["suggestions"]]
    assert len(ids) == 2
    assert 2 not in ids
    assert body["suggestions"][0]["price"] == 12.5
    assert ("catalog", "/snapshot") in seen
    assert ("profile", "/profile") in seen
