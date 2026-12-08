import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import HardPref
from app.models import SessionEvent, SessionRow
from tests.conftest import GRAPH_DISHES, Api, FakeLlm, dish
from tests.helpers import make_snapshot

COLUMNS = (
    "required_tags",
    "excluded_tags",
    "preferred_tags",
    "shown_dish_ids",
    "want_vec",
    "tag_weights",
    "asked_tags",
    "pending_question",
    "intent_text",
)


@pytest.fixture
def gapi(api: Api) -> Api:
    api.fakes.snapshot = make_snapshot(GRAPH_DISHES)
    return api


def _new(api: Api) -> str:
    r = api.client.post("/sessions", json={})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _row(api: Api, sid: str) -> SessionRow:
    with Session(api.engine) as s:
        return s.get(SessionRow, uuid.UUID(sid))


def _cols(api: Api, sid: str) -> dict:
    row = _row(api, sid)
    return {c: getattr(row, c) for c in COLUMNS}


def _events(api: Api, type_: str | None = None) -> list[SessionEvent]:
    with Session(api.engine) as s:
        events = list(s.scalars(select(SessionEvent).order_by(SessionEvent.id)))
    return [e for e in events if type_ is None or e.type == type_]


def _suggest(api: Api, sid: str) -> dict:
    r = api.client.post(f"/sessions/{sid}/suggestions", json={})
    assert r.status_code == 200, r.text
    return r.json()


def _fb(api: Api, sid: str, dish_id: int, rating: str):
    return api.client.post(f"/sessions/{sid}/feedback", json={"dish_id": dish_id, "rating": rating})


def _never(api: Api, sid: str, dish_id: int, scope: str, ingredient: str | None = None):
    body = {"dish_id": dish_id, "scope": scope}
    if ingredient is not None:
        body["ingredient"] = ingredient
    return api.client.post(f"/sessions/{sid}/never-show", json=body)


def _started(api: Api) -> tuple[str, list[int]]:
    sid = _new(api)
    first = [s["id"] for s in _suggest(api, sid)["suggestions"]]
    assert first
    return sid, first


def test_thumb_up_moves_want_vec_and_tag_weights(gapi):
    sid, first = _started(gapi)
    shown = set(_row(gapi, sid).shown_dish_ids)
    r = _fb(gapi, sid, first[0], "up")
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["suggestions"]) == 3
    assert not {s["id"] for s in body["suggestions"]} & shown
    row = _row(gapi, sid)
    assert row.want_vec is not None
    assert row.tag_weights["cuisine:italian"] == 0.5
    assert [e.payload for e in _events(gapi, "feedback")] == [{"dish_id": first[0], "rating": "up"}]


def test_thumb_down_changes_weights_and_never_bans(gapi):
    sid, first = _started(gapi)
    before = list(gapi.fakes.profile.hard_prefs)
    r = _fb(gapi, sid, first[0], "down")
    assert r.status_code == 200, r.text
    assert gapi.fakes.hard_pref_calls == []
    assert gapi.fakes.profile.hard_prefs == before
    assert first[0] not in [s["id"] for s in r.json()["suggestions"]]
    assert _row(gapi, sid).tag_weights["cuisine:italian"] == -0.5


def test_thumb_down_without_want_vec_keeps_it_none(gapi):
    sid, first = _started(gapi)
    assert _row(gapi, sid).want_vec is None
    assert _fb(gapi, sid, first[0], "down").status_code == 200
    assert _row(gapi, sid).want_vec is None


def test_feedback_unshown_dish_is_rejected(gapi):
    sid, _first = _started(gapi)
    unshown = next(d["id"] for d in GRAPH_DISHES if d["id"] not in _row(gapi, sid).shown_dish_ids)
    cols, n = _cols(gapi, sid), len(_events(gapi))
    r = _fb(gapi, sid, unshown, "up")
    assert 400 <= r.status_code < 500
    assert _cols(gapi, sid) == cols and len(_events(gapi)) == n


def test_feedback_unknown_session_404(gapi):
    assert _fb(gapi, str(uuid.uuid4()), 1, "up").status_code == 404


def test_feedback_exhausted_still_saves_feedback(gapi):
    sid, first = _started(gapi)
    with Session(gapi.engine) as db:
        row = db.get(SessionRow, uuid.UUID(sid))
        row.shown_dish_ids = [d["id"] for d in GRAPH_DISHES]
        db.commit()
    r = _fb(gapi, sid, first[0], "down")
    assert r.status_code == 200
    assert r.json()["exhausted"] is True
    assert _row(gapi, sid).tag_weights["cuisine:italian"] == -0.5
    assert len(_events(gapi, "feedback")) == 1


# Dishes 1 and 2 are shown first (score order). Dish 3 shares restaurant 1 and the garlic
# ingredient with dish 1, so it would be picked next unless a ban removes it.
BAN_DISHES = [
    dish(1, 1, [1.0, 0.0], tags={"cuisine": ["italian"], "ingredient": ["garlic"]}),
    dish(2, 2, [0.9, 0.1], tags={"cuisine": ["thai"]}),
    dish(3, 1, [0.0, 1.0], tags={"cuisine": ["italian"], "ingredient": ["garlic"]}),
    dish(4, 4, [0.1, 0.9], tags={"cuisine": ["thai"]}),
    dish(5, 5, [0.5, 0.5], tags={"cuisine": ["italian"]}),
]


@pytest.fixture
def bapi(api: Api) -> Api:
    api.fakes.snapshot = make_snapshot(BAN_DISHES)
    return api


def _started_ban(api: Api) -> str:
    sid, first = _started(api)
    assert first == [1, 2]
    return sid


def test_never_show_restaurant_bans_and_applies_next(bapi):
    sid = _started_ban(bapi)
    r = _never(bapi, sid, 1, "restaurant")
    assert r.status_code == 200, r.text
    assert bapi.fakes.hard_pref_calls == [("banned_restaurant", "1", "feedback")]
    # Dish 3 (same restaurant, unshown) would be next without the ban.
    assert [s["id"] for s in r.json()["suggestions"]] == [4, 5]
    assert 3 not in [s["id"] for s in _suggest(bapi, sid)["suggestions"]]
    assert [e.payload for e in _events(bapi, "never_show")] == [
        {"dish_id": 1, "scope": "restaurant"}
    ]


def test_never_show_dish_is_recorded_and_not_repeated(bapi):
    # A dish-scope ban needs a shown dish, which the session already excludes, so the
    # exclusion itself cannot be shown here; assert the ban reaches Profile and sticks.
    sid = _started_ban(bapi)
    assert _never(bapi, sid, 2, "dish").status_code == 200
    assert bapi.fakes.hard_pref_calls == [("banned_dish", "2", "feedback")]
    assert [(h.type, h.value) for h in bapi.fakes.profile.hard_prefs] == [("banned_dish", "2")]
    assert 2 not in [s["id"] for s in _suggest(bapi, sid)["suggestions"]]


def test_never_show_ingredient_bans_unshown_dish_with_it(bapi):
    sid = _started_ban(bapi)
    r = _never(bapi, sid, 1, "ingredient", "garlic")
    assert r.status_code == 200, r.text
    assert bapi.fakes.hard_pref_calls == [("hated_ingredient", "garlic", "feedback")]
    # Dish 3 has garlic and would be next without the ban.
    assert [s["id"] for s in r.json()["suggestions"]] == [4, 5]
    assert 3 not in [s["id"] for s in _suggest(bapi, sid)["suggestions"]]


def test_never_show_ingredient_not_on_dish_rejected(gapi):
    sid, first = _started(gapi)
    r = _never(gapi, sid, first[0], "ingredient", "tofu")
    assert 400 <= r.status_code < 500
    assert gapi.fakes.hard_pref_calls == []


def test_never_show_profile_down_is_503_and_writes_nothing(gapi):
    sid, first = _started(gapi)
    cols, n = _cols(gapi, sid), len(_events(gapi))
    gapi.fakes.profile_write_down = True
    r = _never(gapi, sid, first[0], "dish")
    assert r.status_code == 503
    assert "UNAVAILABLE" in r.text
    assert _cols(gapi, sid) == cols and len(_events(gapi)) == n


def test_never_show_conflict_counts_as_success(gapi):
    sid, first = _started(gapi)
    gapi.fakes.profile.hard_prefs.append(HardPref(type="banned_dish", value=str(first[0])))
    assert _never(gapi, sid, first[0], "dish").status_code == 200
    assert len(gapi.fakes.profile.hard_prefs) == 1


def test_schema_ingredient_validation(gapi):
    sid, first = _started(gapi)
    for body in (
        {"dish_id": first[0], "scope": "ingredient"},
        {"dish_id": first[0], "scope": "dish", "ingredient": "garlic"},
        {"dish_id": first[0], "scope": "ingredient", "ingredient": "not-an-ingredient"},
    ):
        assert gapi.client.post(f"/sessions/{sid}/never-show", json=body).status_code == 422


def test_feedback_never_returns_a_question_even_if_the_agent_asks(gapi):
    sid, first = _started(gapi)
    before = _row(gapi, sid).agent_questions
    gapi.fakes.llm = FakeLlm({"action": "ask"})
    body = _fb(gapi, sid, first[0], "down").json()
    assert body["kind"] == "suggestions"
    assert body["question"] is None
    assert len(body["suggestions"]) == 3
    assert _row(gapi, sid).agent_questions == before
    assert _row(gapi, sid).pending_question is None


def test_never_show_never_returns_a_question_even_if_the_agent_asks(gapi):
    sid, first = _started(gapi)
    before = _row(gapi, sid).agent_questions
    gapi.fakes.llm = FakeLlm({"action": "ask"})
    body = _never(gapi, sid, first[0], "dish").json()
    assert body["kind"] == "suggestions"
    assert body["question"] is None
    assert len(body["suggestions"]) == 3
    assert _row(gapi, sid).agent_questions == before
    assert _row(gapi, sid).pending_question is None


def _prompt_answers(call) -> str:
    return call.user.split("Answers so far:")[1].split("Dishes already shown:")[0]


def test_thumb_is_not_shown_to_the_agent_as_an_answer(gapi):
    sid, first = _started(gapi)
    llm = FakeLlm(lambda _c: {"action": "recommend", "picks": []})
    gapi.fakes.llm = llm
    _fb(gapi, sid, first[0], "down")
    assert _prompt_answers(llm.calls[0]).strip() == "none"


def test_a_real_answer_is_shown_to_the_agent(gapi):
    sid = _new(gapi)
    q = gapi.client.post(f"/sessions/{sid}/suggestions", json={"ask": True}).json()
    assert q["kind"] == "question"
    tag = q["question"]["tag"]
    llm = FakeLlm({"action": "recommend", "picks": []})
    gapi.fakes.llm = llm
    r = gapi.client.post(f"/sessions/{sid}/answers", json={"tag": tag, "answer": "yes"})
    assert r.status_code == 200, r.text
    assert f"yes: {tag}" in _prompt_answers(llm.calls[0])


def test_feedback_nudges_profile_and_reports_saved(gapi):
    sid, first = _started(gapi)
    assert gapi.fakes.nudge_calls == []
    r = _fb(gapi, sid, first[0], "up")
    assert r.status_code == 200, r.text
    assert r.json()["learning"] == "saved"
    meta = next(d for d in GRAPH_DISHES if d["id"] == first[0])["tags"]
    expected = []
    for group, step in (("cuisine", 0.06), ("dish_type", 0.04), ("ingredient", 0.02)):
        expected += [(f"{group}:{v}", step) for v in meta.get(group, [])]
    assert gapi.fakes.nudge_calls == [sorted(expected)]


def test_nudge_failure_does_not_break_feedback(gapi):
    sid, first = _started(gapi)
    gapi.fakes.profile_write_down = True
    r = _fb(gapi, sid, first[0], "down")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["learning"] == "failed"
    assert body["suggestions"]
    assert gapi.fakes.nudge_calls == []
    assert _row(gapi, sid).tag_weights["cuisine:italian"] == -0.5


def test_other_routes_report_learning_none(gapi):
    sid, _first = _started(gapi)
    assert _suggest(gapi, sid)["learning"] == "none"
    r = _never(gapi, sid, _row(gapi, sid).shown_dish_ids[0], "dish")
    assert r.status_code == 200, r.text
    assert r.json()["learning"] == "none"


def test_feedback_without_learnable_tags_makes_no_nudge_call(api):
    api.fakes.snapshot = make_snapshot(
        [
            dish(i, i, [1.0 - i / 10, i / 10], tags={"diet": ["vegan"], "price": ["cheap"]})
            for i in range(1, 6)
        ]
    )
    sid, first = _started(api)
    r = _fb(api, sid, first[0], "up")
    assert r.status_code == 200, r.text
    assert r.json()["learning"] == "none"
    assert api.fakes.nudge_calls == []
