"""Full loop through the HTTP API: suggest, thumbs down, Never show, order, then a fresh session."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import SessionEvent
from tests.conftest import Api, dish
from tests.helpers import make_snapshot

LOOP_DISHES = [
    dish(1, 1, [1.0, 0.0], tags={"cuisine": ["italian"]}),
    dish(2, 2, [0.9, 0.1], tags={"cuisine": ["thai"], "weight": ["light"]}),
    dish(3, 1, [0.8, 0.2], tags={"cuisine": ["italian"]}),
    dish(4, 3, [0.7, 0.3], tags={"cuisine": ["indian"]}),
    dish(5, 4, [0.6, 0.4], tags={"cuisine": ["chinese"]}),
    dish(6, 5, [0.5, 0.5], tags={"cuisine": ["greek"]}),
    dish(7, 6, [0.4, 0.6], tags={"cuisine": ["mexican"], "weight": ["heavy"]}),
    dish(8, 7, [0.3, 0.7], tags={"cuisine": ["french"]}),
    dish(9, 8, [0.2, 0.8], tags={"cuisine": ["japanese"]}),
    dish(10, 9, [0.1, 0.9], tags={"cuisine": ["korean"]}),
]
ID_TO_RESTAURANT = {d["id"]: d["restaurant_id"] for d in LOOP_DISHES}


def _ids(response) -> list[int]:
    assert response.status_code == 200, response.text
    return [s["id"] for s in response.json()["suggestions"]]


def _first_scores(api: Api) -> dict[int, float]:
    """Scores in the first suggestions of a brand-new session (no LLM, same snapshot)."""
    sid = api.client.post("/sessions", json={}).json()["id"]
    r = api.client.post(f"/sessions/{sid}/suggestions", json={})
    assert r.status_code == 200, r.text
    return {s["id"]: s["score"] for s in r.json()["suggestions"]}


def test_full_loop_suggest_feedback_order_preferences(api: Api):
    api.fakes.snapshot = make_snapshot(LOOP_DISHES)
    api.fakes.llm = None  # score order, so a fresh session is deterministic
    before = _first_scores(api)

    sid = api.client.post("/sessions", json={}).json()["id"]
    first = _ids(api.client.post(f"/sessions/{sid}/suggestions", json={}))
    assert len(first) == 2 and set(first) == set(before)
    seen = set(first)

    down = _ids(
        api.client.post(f"/sessions/{sid}/feedback", json={"dish_id": first[0], "rating": "down"})
    )
    assert len(down) == 3
    assert not set(down) & seen and first[0] not in down
    seen |= set(down)

    # Never show the restaurant of a shown dish; later sets must avoid it.
    target = down[0]
    banned_restaurant = ID_TO_RESTAURANT[target]
    r = api.client.post(
        f"/sessions/{sid}/never-show", json={"dish_id": target, "scope": "restaurant"}
    )
    nxt = _ids(r)
    assert len(nxt) == 3
    assert not set(nxt) & seen
    assert all(ID_TO_RESTAURANT[i] != banned_restaurant for i in nxt)

    # Order a shown dish (from the first set, so it has a score to compare) of another restaurant.
    ordered = first[1]
    ordered_restaurant = ID_TO_RESTAURANT[ordered]
    assert ordered_restaurant != banned_restaurant
    r = api.client.post(f"/sessions/{sid}/orders", json={"dish_id": ordered})
    assert r.status_code == 201, r.text
    assert len(api.fakes.orders) == 1 and api.fakes.orders[0]["dish_id"] == ordered
    prefs = {(p.type, p.value): p.weight for p in api.fakes.profile.preferables}
    expected = {("restaurant", str(ordered_restaurant)): 0.25}
    for group, values in LOOP_DISHES[ordered - 1]["tags"].items():
        for v in values:
            expected[("tag", f"{group}:{v}")] = 0.25
    assert prefs == expected

    with Session(api.engine) as s:
        events = s.scalars(
            select(SessionEvent)
            .where(SessionEvent.session_id == uuid.UUID(sid))
            .order_by(SessionEvent.id)
        ).all()
    types = [e.type for e in events]
    # Feedback and Never show each write their own event, then the "suggestions" event of the
    # set they return.
    assert types == [
        "suggestions",
        "feedback",
        "suggestions",
        "never_show",
        "suggestions",
        "order",
    ]
    assert [t for i, t in enumerate(types) if t != "suggestions" or i == 0] == [
        "suggestions",
        "feedback",
        "never_show",
        "order",
    ]

    # A NEW session now scores that restaurant's dish higher (same snapshot, no LLM).
    after = _first_scores(api)
    assert ordered in after
    assert after[ordered] > before[ordered]
