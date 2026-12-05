"""Every LLM or embedding failure gives a valid score-order set or a rephrase, never an error."""

import numpy as np
import pytest
from dish_common import UnavailableError
from dish_embeddings import EmbeddingError

from app.agent.graph import REPHRASE_MESSAGE
from app.agent.llm import LlmError
from app.agent.state import AgentRequest
from app.clients import HardPref, ProfileData
from app.suggest import pick_suggestions
from tests.conftest import (
    GRAPH_TAGS,
    FakeEmbedder,
    FakeLlm,
    graph_fakes,
    intent,
    make_runner,
    recommend,
    session_state,
)


def _ids(result) -> list[int]:
    return [c.dish_id for c in result.picks]


def _assert_fallback(result, count: int = 2) -> None:
    assert result.kind == "suggestions"
    assert result.source == "fallback"
    assert result.exhausted is False
    assert dict(result.reasons) == {}
    assert len(result.picks) == count
    assert list(result.picks) == pick_suggestions(result.index, result.ctx, count)


def _run(llm, state=None, request=None, **fakes_kw):
    fakes = graph_fakes(llm=llm, **fakes_kw)
    return make_runner(fakes).run(state or session_state(), request or AgentRequest())


def test_llm_not_configured():
    _assert_fallback(_run(None))


def test_llm_error():
    llm = FakeLlm(LlmError("timeout"))
    _assert_fallback(_run(llm))
    assert len(llm.calls) == 1


def test_arbitrary_exception():
    _assert_fallback(_run(FakeLlm(ValueError("weird"))))


@pytest.mark.parametrize(
    "output",
    [
        {"picks": [{"id": 3, "reason": "x"}]},  # action missing
        {"action": "maybe"},
        {"action": "recommend", "picks": "3,5"},  # picks not a list
        {"action": "recommend"},
    ],
)
def test_bad_output_shapes(output):
    _assert_fallback(_run(FakeLlm(output)))


@pytest.mark.parametrize(
    "picks",
    [
        [],
        [{"id": 999, "reason": "x"}, {"id": 1000, "reason": "y"}],  # unknown ids
        [{"id": 999, "reason": "x"}, {"id": 999, "reason": "x"}],  # duplicate unknown ids
        [{"id": "3", "reason": "x"}, {"id": True, "reason": "x"}, {"id": 5.0, "reason": "x"}],
        [3, 5],  # items not objects
    ],
)
def test_no_usable_picks(picks):
    _assert_fallback(_run(FakeLlm({"action": "recommend", "picks": picks})))


def test_picks_all_banned():
    profile = ProfileData(
        favorites=[],
        hard_prefs=[
            HardPref(type="banned_dish", value="3"),
            HardPref(type="banned_dish", value="5"),
        ],
        preferables=[],
    )
    result = _run(FakeLlm(recommend(3, 5)), profile=profile)
    _assert_fallback(result)
    assert not {3, 5} & set(_ids(result))


def test_picks_all_already_shown():
    state = session_state(shown=(3, 5))
    result = _run(FakeLlm(recommend(3, 5)), state=state)
    _assert_fallback(result, count=3)
    assert not {3, 5} & set(_ids(result))


def test_duplicate_valid_id_is_kept_once():
    result = _run(FakeLlm(recommend((5, "curry"), (5, "curry again"))))
    assert result.source == "agent"
    assert _ids(result).count(5) == 1
    assert len(result.picks) == 2
    assert dict(result.reasons) == {5: "curry"}


def test_reason_of_wrong_type_keeps_dish_without_llm_reason():
    llm = FakeLlm({"action": "recommend", "picks": [{"id": 3, "reason": 5}, {"id": 5}]})
    result = _run(llm)
    assert result.source == "agent"
    assert _ids(result) == [3, 5]
    assert dict(result.reasons) == {}


def test_reasons_only_for_kept_llm_picks():
    llm = FakeLlm(recommend((3, "salad"), (999, "invented dish")))
    result = _run(llm)
    assert result.source == "agent"
    assert _ids(result) == [3, 1]  # 999 dropped, score order fills in
    assert dict(result.reasons) == {3: "salad"}


def test_agent_ask_without_splitting_tag_falls_back():
    llm = FakeLlm({"action": "ask"})
    state = session_state(asked_tags=GRAPH_TAGS)
    result = _run(llm, state=state)
    _assert_fallback(result)
    assert len(llm.calls) == 1
    assert result.state.agent_questions == 0
    assert result.state.pending_question is None


def test_user_question_without_splitting_tag_returns_suggestions():
    llm = FakeLlm()
    state = session_state(asked_tags=GRAPH_TAGS)
    result = _run(llm, state=state, request=AgentRequest(ask=True))
    assert llm.calls == []
    assert result.kind == "suggestions"
    assert result.source == "fallback"
    assert result.message == "Nothing useful to ask right now."
    assert list(result.picks) == pick_suggestions(result.index, result.ctx, 2)
    assert result.state.shown == tuple(_ids(result))
    assert result.state.asked_tags == GRAPH_TAGS
    assert result.state.pending_question is None


# --- parse_intent failures: rephrase, nothing else runs, state unchanged ---------------------


def _assert_rephrase(result, state, llm) -> None:
    assert result.kind == "rephrase"
    assert result.message == REPHRASE_MESSAGE
    assert REPHRASE_MESSAGE == "I couldn't turn that into filters. Please rephrase."
    assert result.picks == ()
    assert result.question is None
    assert result.state is state
    if llm is not None:
        assert [c.tool for c in llm.calls] in ([], ["set_intent"])


def test_free_text_without_llm_is_rephrase():
    state = session_state()
    result = _run(None, state=state, request=AgentRequest(free_text="spicy"))
    _assert_rephrase(result, state, None)


@pytest.mark.parametrize(
    "output",
    [
        LlmError("timeout"),
        RuntimeError("boom"),
        intent(required=["flavor:nonsense", "nogroup"], excluded=["x:y"]),  # all invalid
        intent(),  # nothing at all
        intent(required=["weight:light"], excluded=["weight:light"]),  # conflict
        {"required_tags": "weight:light", "excluded_tags": [], "preferred_tags": []},
    ],
)
def test_parse_intent_failures_rephrase(output):
    llm = FakeLlm(output)
    state = session_state()
    result = _run(llm, state=state, request=AgentRequest(free_text="hmm"))
    _assert_rephrase(result, state, llm)
    assert len(llm.calls) == 1


def test_conflict_with_existing_session_tag_is_rephrase():
    llm = FakeLlm(intent(required=["weight:light"]))
    state = session_state(excluded=frozenset({"weight:light"}))
    result = _run(llm, state=state, request=AgentRequest(free_text="light"))
    _assert_rephrase(result, state, llm)


# --- embedding problems: tags still apply, no blend ------------------------------------------


@pytest.mark.parametrize(
    "embedder",
    [
        None,
        FakeEmbedder(vector=EmbeddingError("down")),
        FakeEmbedder(vector=RuntimeError("down")),
        FakeEmbedder(model_id="other-model"),
        FakeEmbedder(dimensions=3, vector=(0.0, 1.0, 0.0)),
    ],
)
def test_embedding_problem_skips_blend_only(embedder):
    old = np.array([1.0, 0.0], dtype=np.float32)
    llm = FakeLlm(intent(required=["weight:light"]), recommend(2, 3))
    state = session_state(want_vec=old)
    result = _run(llm, state=state, request=AgentRequest(free_text="light"), embedder=embedder)
    assert result.kind == "suggestions"
    assert result.source == "agent"
    assert result.state.required == frozenset({"weight:light"})
    assert np.allclose(result.state.want_vec, old)
    assert _ids(result) == [2, 3]


def test_model_mismatch_does_not_call_the_embedder():
    embedder = FakeEmbedder(model_id="other-model")
    llm = FakeLlm(intent(required=["weight:light"]), recommend(2, 3))
    _run(llm, request=AgentRequest(free_text="light"), embedder=embedder)
    assert embedder.calls == []


# --- Profile / Catalog failures fail closed --------------------------------------------------


def test_profile_unavailable_propagates():
    llm = FakeLlm()
    with pytest.raises(UnavailableError):
        _run(llm, profile_down=True)
    assert llm.calls == []


def test_catalog_unavailable_propagates():
    llm = FakeLlm()
    with pytest.raises(UnavailableError):
        _run(llm, catalog_down=True)
    assert llm.calls == []
