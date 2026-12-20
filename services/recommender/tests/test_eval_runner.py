import pytest

from app.agent.llm import LlmError
from app.index import CatalogIndex
from eval.runner import CountingLlm, profile_for, run_scenario
from eval.scenarios import Scenario
from tests.conftest import DEFAULT_DISHES, FakeLlm, intent, recommend
from tests.helpers import make_snapshot


def _index() -> CatalogIndex:
    return CatalogIndex.from_snapshot(make_snapshot(DEFAULT_DISHES))


def _scenario(**kw) -> Scenario:
    return Scenario(id="s1", name="S1", split="tune", **kw)


def _tools(llm: FakeLlm) -> list[str]:
    return [c.tool for c in llm.calls]


def test_score_mode_withholds_the_agent_call_but_parses_free_text():
    llm = FakeLlm(intent(required=["cuisine:thai"]))
    s = _scenario(free_text="something thai")

    rec = run_scenario(s, _index(), "score", llm)

    assert _tools(llm) == ["set_intent"]
    # Round 1 is withheld; round 2 has nothing left to pick (exhausted), so the agent is not called.
    assert rec.sources == ["withheld", "exhausted"]
    assert all(d in {2, 4} for d in rec.rounds[0] + rec.rounds[1])
    assert rec.required_tags == ("cuisine:thai",)


def test_agent_mode_uses_llm_picks_and_keeps_reasons():
    llm = FakeLlm(recommend((1, "Italian classic"), 2), recommend(3, 4, 5))

    rec = run_scenario(_scenario(), _index(), "agent", llm)

    assert rec.rounds == [[1, 2], [3, 4, 5]]
    assert rec.sources == ["agent", "agent"]
    assert rec.reasons[1] == "Italian classic"
    assert rec.raw_reasons[1] == "Italian classic"
    assert (rec.input_tokens, rec.output_tokens) == (22, 14)


def test_llm_error_is_recorded_as_fallback_with_picks_still_present():
    llm = FakeLlm(LlmError, LlmError)

    rec = run_scenario(_scenario(), _index(), "agent", llm)

    assert rec.sources == ["fallback", "fallback"]
    assert [len(r) for r in rec.rounds] == [2, 3]


def test_unknown_favorite_dish_id_is_rejected():
    with pytest.raises(ValueError, match="not in the snapshot"):
        run_scenario(_scenario(favorite_dish_ids=(999,)), _index(), "agent", None)


def test_no_llm_runs_score_order_without_repeats():
    rec = run_scenario(_scenario(), _index(), "agent", None)

    flat = rec.rounds[0] + rec.rounds[1]
    assert len(flat) == len(set(flat)) == 5
    assert rec.sources == ["fallback", "fallback"]


def test_free_text_that_cannot_be_parsed_records_an_empty_round():
    rec = run_scenario(_scenario(free_text="like x"), _index(), "agent", None)

    assert rec.rounds[0] == []


def test_matching_is_reported_from_the_first_round():
    llm = FakeLlm(intent(required=["cuisine:thai"]))
    rec = run_scenario(_scenario(free_text="thai"), _index(), "score", llm)

    assert rec.matching == 2


def test_profile_for_maps_scenario_fields():
    s = _scenario(
        favorite_dish_ids=(1,),
        favorite_cuisines=("thai",),
        hated_ingredients=frozenset({"cilantro"}),
        tag_weights={"cuisine:thai": 0.5},
    )
    p = profile_for(s)
    assert p.favorites == [1] and p.favorite_cuisines == ["thai"]
    assert [(h.type, h.value) for h in p.hard_prefs] == [("hated_ingredient", "cilantro")]
    assert [(x.type, x.value, x.weight) for x in p.preferables] == [("tag", "cuisine:thai", 0.5)]


def test_counting_llm_sums_tokens_and_calls():
    inner = FakeLlm(recommend(1), recommend(2))
    counting = CountingLlm(inner)
    from app.agent.prompts import AGENT_TOOL

    counting.call("s", "u", AGENT_TOOL)
    counting.call("s", "u", AGENT_TOOL)
    assert (counting.input_tokens, counting.output_tokens, counting.calls) == (22, 14, 2)


def test_answers_become_session_tag_weights():
    plain = run_scenario(_scenario(), _index(), "score", None)
    liked = run_scenario(_scenario(answers={"cuisine:thai": 1.0}), _index(), "score", None)

    assert plain.rounds[0] == [1, 2]  # no signal: id order
    assert liked.rounds[0] == [2, 4]  # the two Thai dishes lead
