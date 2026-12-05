import pytest

from app.agent.parse import (
    AgentDecision,
    BadOutput,
    Intent,
    parse_agent_output,
    parse_intent_output,
)


def test_valid_recommend():
    d = parse_agent_output(
        {"action": "recommend", "picks": [{"id": 3, "reason": "Light and hot."}, {"id": 5}]}
    )
    assert d == AgentDecision("recommend", [3, 5], {3: "Light and hot."})


def test_valid_ask():
    assert parse_agent_output({"action": "ask"}) == AgentDecision("ask", [], {})


@pytest.mark.parametrize("data", [None, [], "x", {"action": "other"}, {}, {"action": 1}])
def test_bad_shape_or_action(data):
    with pytest.raises(BadOutput):
        parse_agent_output(data)


@pytest.mark.parametrize("picks", [None, "x", {"id": 1}, 5])
def test_recommend_picks_must_be_list(picks):
    with pytest.raises(BadOutput):
        parse_agent_output({"action": "recommend", "picks": picks})
    with pytest.raises(BadOutput):
        parse_agent_output({"action": "recommend"})


def test_non_int_bool_duplicate_and_odd_picks_dropped():
    picks = [
        {"id": "1", "reason": "a"},
        {"id": True, "reason": "b"},
        {"id": 1.0},
        {"id": 2, "reason": "ok"},
        {"id": 2, "reason": "dup"},
        7,
        None,
        {"reason": "no id"},
        {"id": 4},
    ]
    d = parse_agent_output({"action": "recommend", "picks": picks})
    assert d.picks == [2, 4]
    assert d.reasons == {2: "ok"}


@pytest.mark.parametrize("reason", [5, None, "", "   ", "x" * 201, ["a"]])
def test_bad_reasons_dropped(reason):
    d = parse_agent_output({"action": "recommend", "picks": [{"id": 1, "reason": reason}]})
    assert d.picks == [1]
    assert d.reasons == {}


def test_reason_stripped_and_200_ok():
    d = parse_agent_output(
        {"action": "recommend", "picks": [{"id": 1, "reason": "  " + "x" * 200 + " "}]}
    )
    assert d.reasons == {1: "x" * 200}


def test_more_than_four_truncated():
    picks = [{"id": i, "reason": "r"} for i in range(1, 9)]
    d = parse_agent_output({"action": "recommend", "picks": picks})
    assert d.picks == [1, 2, 3, 4]
    assert set(d.reasons) == {1, 2, 3, 4}


def test_intent_happy_path():
    i = parse_intent_output(
        {
            "required_tags": ["diet:vegan"],
            "excluded_tags": ["spice:hot"],
            "preferred_tags": ["weight:light"],
        }
    )
    assert i == Intent(
        frozenset({"diet:vegan"}), frozenset({"spice:hot"}), frozenset({"weight:light"})
    )


def test_intent_unknown_tags_dropped():
    i = parse_intent_output(
        {"required_tags": ["diet:vegan", "nope:x", 5, "weight:zzz"], "preferred_tags": "bad"}
    )
    assert i == Intent(frozenset({"diet:vegan"}), frozenset(), frozenset())


def test_intent_conflict_none():
    assert (
        parse_intent_output({"required_tags": ["diet:vegan"], "excluded_tags": ["diet:vegan"]})
        is None
    )
    assert (
        parse_intent_output({"preferred_tags": ["diet:vegan"], "excluded_tags": ["diet:vegan"]})
        is None
    )


def test_intent_empty_or_non_dict_none():
    assert parse_intent_output({"required_tags": ["bad"]}) is None
    assert parse_intent_output({}) is None
    assert parse_intent_output(None) is None
    assert parse_intent_output([1]) is None


SPACED = {
    "required_tags": ["temperature: hot_dish", "weight: light"],
    "excluded_tags": [],
    "preferred_tags": [],
}


def test_intent_real_model_output_with_spaces_after_colon():
    i = parse_intent_output(SPACED)
    assert i == Intent(
        frozenset({"temperature:hot_dish", "weight:light"}), frozenset(), frozenset()
    )


@pytest.mark.parametrize(
    "raw", ["Temperature : Hot_Dish ", "TEMPERATURE:HOT_DISH", " temperature :hot_dish"]
)
def test_intent_normalizes_case_and_colon_spacing(raw):
    i = parse_intent_output({"required_tags": [raw]})
    assert i is not None and i.required == frozenset({"temperature:hot_dish"})


def test_intent_still_invalid_after_normalization_is_dropped():
    i = parse_intent_output({"required_tags": ["weight:", "weight: light", 5]})
    assert i is not None and i.required == frozenset({"weight:light"})
    assert parse_intent_output({"required_tags": ["weight:"]}) is None
