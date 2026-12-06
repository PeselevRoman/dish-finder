"""Property test (NFR1): hostile LLM output through the whole graph never yields an ineligible dish.

Every assertion is computed from the raw dish dicts and the scenario's own exclusions, never
through `search` or `filter_mask`.
"""

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.agent.graph import FIRST_SET_COUNT, NEXT_SET_COUNT
from app.agent.state import AgentRequest
from app.clients import HardPref, ProfileData
from app.deps import get_index_provider
from app.domain import Exclusions
from app.main import app
from app.search import SHORTLIST_SIZE
from tests.conftest import Api, FakeEmbedder, FakeLlm, Fakes, make_runner, session_state
from tests.helpers import make_snapshot
from tests.test_property import (
    DIM,
    TAG_POOL,
    _assert_size_and_variety,
    _tagset,
    scenarios,
)

KINDS = {"suggestions", "question", "rephrase"}
SOURCES = {"agent", "fallback"}
WEIRD_IDS = [True, False, None, "3", 2.5, float("nan"), 10**30, -(10**30), -1, 0, 5000, [1], {}]
GARBAGE_REASONS = [None, 7, "", "   ", "x" * 500, "ok reason", ["a"], {"a": 1}, "bad" + chr(7)]
BAD_TAGS = ["", "nope", "cuisine:", ":x", "cuisine:thai:extra", "weight:light", 5, None, "A:B"]
VECTORS = [(0.0,) * DIM, (float("nan"),) * DIM, (float("inf"),) * DIM, (1.0, 2.0), (1.0,) * DIM]


@st.composite
def llm_outputs(draw, all_ids, session_hostile):
    """One hostile agent output: random action, mixed good/bad/duplicate ids, garbage reasons."""
    action = draw(st.sampled_from(["recommend", "recommend", "recommend", "ask", "bogus", None]))
    pool = [*all_ids, *session_hostile, *WEIRD_IDS]
    picks = []
    for _ in range(draw(st.integers(0, 8))):
        pick_id = draw(st.sampled_from(pool))
        item = {"id": pick_id, "reason": draw(st.sampled_from(GARBAGE_REASONS))}
        if draw(st.integers(0, 9)) == 0:
            item = draw(st.sampled_from([None, 3, "x", [], {"reason": "no id"}]))
        picks.append(item)
        if draw(st.integers(0, 4)) == 0:
            picks.append(dict(item) if isinstance(item, dict) else item)  # duplicate
    out: dict = {"picks": picks}
    if action is not None:
        out["action"] = action
    if draw(st.integers(0, 14)) == 0:
        return draw(st.sampled_from([None, [], "recommend", 5, {"action": "recommend"}]))
    return out


@st.composite
def intent_outputs(draw, excluded_tag):
    """Hostile set_intent output, in some examples naming a tag the Profile excludes."""
    pool = [*TAG_POOL, *BAD_TAGS, excluded_tag]

    def tags():
        return draw(st.lists(st.sampled_from(pool), max_size=3))

    if draw(st.integers(0, 12)) == 0:
        return draw(st.sampled_from([None, [], "x", {"required_tags": "cuisine:thai"}]))
    return {
        "required_tags": tags(),
        "excluded_tags": tags(),
        "preferred_tags": tags(),
    }


@settings(max_examples=300, deadline=None)
@given(scenarios(), st.data())
def test_hostile_llm_never_yields_an_ineligible_dish(scenario, data):
    dishes, ctx, hostile, _count = scenario
    ex, tags = ctx.exclusions, ctx.session_tags
    all_ids = [d["id"] for d in dishes] + [1000, 1001]
    hated_tag = f"ingredient:{min(ex.hated_ingredients)}" if ex.hated_ingredients else "x:y"

    prefs = [HardPref(type="banned_restaurant", value=str(r)) for r in ex.banned_restaurants]
    prefs += [HardPref(type="banned_dish", value=str(i)) for i in ex.banned_dishes]
    prefs += [HardPref(type="hated_ingredient", value=i) for i in ex.hated_ingredients]
    profile = ProfileData(favorites=data.draw(st.lists(st.sampled_from(all_ids), max_size=3)),
                          hard_prefs=prefs, preferables=[])  # fmt: skip

    # Turn one may carry free text (two LLM calls); turn two is a plain request.
    use_text = data.draw(st.booleans())
    outputs: list = []
    if use_text:
        outputs.append(data.draw(intent_outputs(hated_tag)))
    outputs.append(data.draw(llm_outputs(all_ids, hostile)))
    outputs.append(data.draw(llm_outputs(all_ids, hostile)))
    llm = FakeLlm(*outputs) if data.draw(st.integers(0, 9)) else None  # sometimes no LLM at all

    vector = data.draw(st.sampled_from(VECTORS))
    embedder = FakeEmbedder(model_id="test-model", dimensions=DIM, vector=vector)
    fakes = Fakes(
        profile=profile,
        snapshot=make_snapshot(dishes, model="test-model"),
        llm=llm,
        embedder=embedder,
    )
    asked = tuple(data.draw(st.lists(st.sampled_from(TAG_POOL), unique=True, max_size=4)))
    state = session_state(
        required=tags.required,
        excluded=tags.excluded,
        preferred=tags.preferred,
        want_vec=ctx.want_vec,
        shown=tuple(sorted(ctx.shown)),
        asked_tags=asked,
        agent_questions=data.draw(st.integers(0, 4)),
    )
    runner = make_runner(fakes)

    requests = [AgentRequest(free_text="something nice" if use_text else None)]
    requests.append(AgentRequest(ask=data.draw(st.integers(0, 5)) == 0))
    for request in requests:
        before = state
        result = runner.run(before, request)
        _check(result, before, request, dishes, ex)
        state = result.state


def _check(result, before, request, dishes, ex):
    assert result.kind in KINDS
    assert result.source in SOURCES
    new = result.state
    shown0 = set(before.shown)
    required, excluded = new.required, new.excluded  # merged tags for free-text examples
    # session tags only ever grow, and a plain request leaves them untouched
    assert before.required <= required and before.excluded <= excluded
    if not request.free_text:
        assert (required, excluded) == (before.required, before.excluded)

    if result.kind == "question":
        assert result.picks == ()
        q = result.question
        assert q is not None
        assert q.tag not in required
        assert q.tag not in excluded
        assert q.tag not in before.asked_tags
        assert new.shown == before.shown
        return
    if result.kind == "rephrase":
        assert result.picks == ()
        assert new == before
        return

    if result.exhausted:
        # The state is returned unchanged, so merged free-text tags are not visible here.
        assert result.picks == ()
        if not request.free_text:
            assert not [d for d in dishes if _eligible_raw_with(d, ex, required, excluded, shown0)]
        return

    hated = {f"ingredient:{i}" for i in ex.hated_ingredients}
    ids = [c.dish_id for c in result.picks]
    by_id = {d["id"]: d for d in dishes}
    for c in result.picks:
        dish = by_id[c.dish_id]
        tags = _tagset(dish)
        assert c.restaurant_id == dish["restaurant_id"]
        assert c.restaurant_id not in ex.banned_restaurants
        assert c.dish_id not in ex.banned_dishes
        assert not hated & tags
        assert required <= tags
        assert not excluded & tags
        assert c.dish_id not in before.shown
        assert isinstance(c.dish_id, int) and not isinstance(c.dish_id, bool)
    assert len(ids) == len(set(ids))
    assert set(result.reasons) <= set(ids)
    assert new.shown == (*before.shown, *ids)

    count = FIRST_SET_COUNT if not before.shown else NEXT_SET_COUNT
    assert len(ids) <= count
    pool = [d for d in dishes if _eligible_raw_with(d, ex, required, excluded, shown0)]
    _assert_size_and_variety(
        result.picks, count, len(pool), len({d["restaurant_id"] for d in pool}), cap=SHORTLIST_SIZE
    )
    assert pool


def _eligible_raw_with(d, ex, required, excluded, shown) -> bool:
    """Independent oracle on the raw dish dict, with the merged session tags."""
    hated = {f"ingredient:{i}" for i in ex.hated_ingredients}
    t = _tagset(d)
    return (
        d["restaurant_id"] not in ex.banned_restaurants
        and d["id"] not in ex.banned_dishes
        and d["id"] not in shown
        and not hated & t
        and required <= t
        and not excluded & t
    )


@settings(
    max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(scenarios(min_dishes=3), st.data())
def test_never_show_ban_holds_for_the_rest_of_the_session(api: Api, scenario, data):
    """After Never show (each scope) on a shown dish, nothing returned later violates the ban."""
    dishes, ctx, _hostile, _count = scenario
    ex = ctx.exclusions
    prefs = [HardPref(type="banned_restaurant", value=str(r)) for r in ex.banned_restaurants]
    prefs += [HardPref(type="banned_dish", value=str(i)) for i in ex.banned_dishes]
    prefs += [HardPref(type="hated_ingredient", value=i) for i in ex.hated_ingredients]
    api.fakes.profile = ProfileData(favorites=[], hard_prefs=prefs, preferables=[])
    api.fakes.snapshot = make_snapshot(dishes, model="test-model")
    api.fakes.llm = None  # score order, fully deterministic
    api.fakes.hard_pref_calls.clear()
    app.dependency_overrides[get_index_provider]()._state = None  # fixture provider caches
    by_id = {d["id"]: d for d in dishes}

    sid = api.client.post("/sessions", json={}).json()["id"]
    shown: set[int] = set()
    banned = ex

    def call(path: str, body: dict) -> list[int]:
        r = api.client.post(f"/sessions/{sid}/{path}", json=body)
        assert r.status_code == 200, r.text
        ids = [s["id"] for s in r.json()["suggestions"]]
        for dish_id in ids:  # the M3 oracle, with the ban added to the exclusions
            assert _eligible_raw_with(by_id[dish_id], banned, frozenset(), frozenset(), shown)
        shown.update(ids)
        return ids

    call("suggestions", {})
    for scope in data.draw(st.permutations(["restaurant", "dish", "ingredient"])):
        if not shown:
            break
        dish_id = data.draw(st.sampled_from(sorted(shown)))
        body = {"dish_id": dish_id, "scope": scope}
        if scope == "ingredient":
            options = by_id[dish_id]["tags"].get("ingredient", [])
            if not options:
                continue
            body["ingredient"] = data.draw(st.sampled_from(options))
        # the ban is in force from the moment Profile has it, including in this very response
        d = by_id[dish_id]
        banned = Exclusions(
            banned_restaurants=banned.banned_restaurants
            | ({d["restaurant_id"]} if scope == "restaurant" else set()),
            banned_dishes=banned.banned_dishes | ({dish_id} if scope == "dish" else set()),
            hated_ingredients=banned.hated_ingredients
            | ({body["ingredient"]} if scope == "ingredient" else set()),
        )
        call("never-show", body)
        for _ in range(data.draw(st.integers(0, 3))):
            if data.draw(st.booleans()) or not shown:
                call("suggestions", {})
            else:
                rating = data.draw(st.sampled_from(["up", "down"]))
                call("feedback", {"dish_id": data.draw(st.sampled_from(sorted(shown))),
                                  "rating": rating})  # fmt: skip
