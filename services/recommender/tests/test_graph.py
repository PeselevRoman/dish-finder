"""Routing through the agent graph with a scripted LLM (no DB, no HTTP, no Bedrock)."""

import logging

import numpy as np

from app.agent.prompts import PROMPT_VERSION
from app.agent.state import AgentRequest
from app.clients import HardPref, Preferable, ProfileData
from app.suggest import pick_suggestions
from tests.conftest import (
    FakeEmbedder,
    FakeLlm,
    Fakes,
    RecordingTracer,
    dish,
    graph_fakes,
    intent,
    make_runner,
    recommend,
    session_state,
)
from tests.helpers import make_snapshot

LIGHT = {2, 3, 5, 7}


def _ids(result) -> list[int]:
    return [c.dish_id for c in result.picks]


def _prompt_text(llm: FakeLlm) -> str:
    return "\n".join(c.system + "\n" + c.user for c in llm.calls)


def test_recommend_makes_one_call_and_returns_agent_picks_with_reasons():
    llm = FakeLlm(recommend((5, "A vegan curry."), (3, "A light salad.")))
    fakes = graph_fakes(llm=llm)
    state = session_state()

    result = make_runner(fakes).run(state, AgentRequest())

    assert [c.tool for c in llm.calls] == ["respond"]
    assert result.kind == "suggestions"
    assert result.source == "agent"
    assert _ids(result) == [5, 3]
    assert dict(result.reasons) == {5: "A vegan curry.", 3: "A light salad."}
    assert result.question is None
    assert result.exhausted is False
    assert result.state.shown == (5, 3)


def test_reason_with_a_fact_the_dish_lacks_is_dropped_and_others_are_kept():
    # Caesar Salad has no cheese or lime in its data; Tofu Curry is vegan.
    llm = FakeLlm(recommend((5, "A vegan curry."), (3, "A salad with cheese and lime.")))
    state = session_state()

    result = make_runner(graph_fakes(llm=llm)).run(state, AgentRequest())

    assert result.source == "agent"
    assert _ids(result) == [5, 3]
    assert dict(result.reasons) == {5: "A vegan curry."}
    # The model's own reasons stay on the result so the eval can measure what the guard replaced.
    assert dict(result.raw_reasons) == {5: "A vegan curry.", 3: "A salad with cheese and lime."}


def test_grounding_guard_replacement_is_logged(caplog):
    llm = FakeLlm(recommend((5, "A vegan curry."), (3, "A salad with cheese and lime.")))
    with caplog.at_level(logging.INFO, logger="app.agent.graph"):
        make_runner(graph_fakes(llm=llm)).run(session_state(), AgentRequest())
    assert "grounding guard replaced 1 of 2 reasons" in caplog.text


def test_a_reason_naming_a_favorite_dish_is_kept():
    # "thai" is a cuisine term the Caesar Salad lacks; here it only names the user's favorite.
    llm = FakeLlm(recommend((3, "Lighter than your favorite Pad Thai.")))
    fakes = graph_fakes(llm=llm, profile=ProfileData(favorites=[2], hard_prefs=[], preferables=[]))

    result = make_runner(fakes).run(session_state(), AgentRequest())

    assert dict(result.reasons) == {3: "Lighter than your favorite Pad Thai."}


def test_free_text_parses_then_recommends_and_filters():
    llm = FakeLlm(intent(required=["weight:light"]), recommend(1, 2))
    fakes = graph_fakes(llm=llm, embedder=FakeEmbedder(vector=(0.0, 1.0)))
    state = session_state()

    result = make_runner(fakes).run(state, AgentRequest(free_text="something light"))

    assert [c.tool for c in llm.calls] == ["set_intent", "respond"]
    assert "something light" in llm.calls[0].user
    # The heavy dish 1 is not even a candidate in the agent prompt.
    assert "Margherita" not in llm.calls[1].user
    assert result.kind == "suggestions"
    assert set(_ids(result)) <= LIGHT
    assert 1 not in _ids(result)
    assert result.state.required == frozenset({"weight:light"})
    assert result.state.intent_text == "something light"
    assert np.allclose(result.state.want_vec, [0.0, 1.0])
    assert np.allclose(result.ctx.want_vec, [0.0, 1.0])
    assert "weight:light" in result.ctx.session_tags.required


def test_free_text_blends_into_existing_want_vector():
    llm = FakeLlm(intent(preferred=["weight:light"]), recommend(2, 3))
    fakes = graph_fakes(llm=llm, embedder=FakeEmbedder(vector=(0.0, 1.0)))
    state = session_state(want_vec=np.array([1.0, 0.0], dtype=np.float32))

    result = make_runner(fakes).run(state, AgentRequest(free_text="light"))

    expected = np.array([1.0, 1.0]) / np.sqrt(2.0)
    assert np.allclose(result.state.want_vec, expected)
    assert result.state.preferred == frozenset({"weight:light"})


def test_user_requested_question_makes_no_llm_call():
    llm = FakeLlm()
    fakes = graph_fakes(llm=llm)
    state = session_state(shown=(8,))

    result = make_runner(fakes).run(state, AgentRequest(ask=True))

    assert llm.calls == []
    assert result.kind == "question"
    assert result.picks == ()
    assert result.question is not None
    assert result.question.tag in result.state.asked_tags
    assert result.state.pending_question == result.question.tag
    assert result.state.agent_questions == 0
    assert result.state.shown == (8,)


def test_agent_ask_returns_question_and_counts_it():
    llm = FakeLlm({"action": "ask"})
    fakes = graph_fakes(llm=llm)
    state = session_state(agent_questions=1)

    result = make_runner(fakes).run(state, AgentRequest())

    assert [c.tool for c in llm.calls] == ["respond"]
    assert result.kind == "question"
    assert result.source == "agent"
    assert result.question is not None
    assert result.state.agent_questions == 2
    assert result.state.pending_question == result.question.tag
    assert result.question.tag in result.state.asked_tags
    assert result.state.shown == ()


def test_agent_ask_at_cap_falls_back_to_score_order():
    llm = FakeLlm({"action": "ask"})
    fakes = graph_fakes(llm=llm)
    state = session_state(agent_questions=3)

    result = make_runner(fakes).run(state, AgentRequest())

    assert len(llm.calls) == 1
    assert result.kind == "suggestions"
    assert result.source == "fallback"
    assert list(result.picks) == pick_suggestions(result.index, result.ctx, 2)
    assert result.state.agent_questions == 3
    assert result.state.pending_question is None


def test_no_eligible_dishes_is_exhausted_without_llm_call():
    llm = FakeLlm()
    fakes = graph_fakes(llm=llm)
    state = session_state(shown=tuple(range(1, 9)))

    result = make_runner(fakes).run(state, AgentRequest())

    assert llm.calls == []
    assert result.exhausted is True
    assert result.picks == ()
    assert result.state is state


def test_exhausted_after_parsed_free_text_never_calls_the_agent():
    llm = FakeLlm(intent(required=["weight:heavy"]))
    fakes = graph_fakes(llm=llm)
    # Only the light dish 5 is left unshown, and the text requires heavy.
    state = session_state(shown=(1, 2, 3, 4, 6, 7, 8))

    result = make_runner(fakes).run(state, AgentRequest(free_text="something heavy"))

    assert [c.tool for c in llm.calls] == ["set_intent"]
    assert result.exhausted is True
    assert result.picks == ()
    assert result.state is state


def test_recommend_extends_shown_and_counts_two_then_three():
    fakes = graph_fakes(llm=None)
    runner = make_runner(fakes)

    first = runner.run(session_state(), AgentRequest())
    assert len(first.picks) == 2
    assert first.state.shown == tuple(_ids(first))

    second = runner.run(first.state, AgentRequest())
    assert len(second.picks) == 3
    assert not set(_ids(second)) & set(_ids(first))
    assert second.state.shown == tuple(_ids(first)) + tuple(_ids(second))


def test_second_request_never_repeats_shown_even_if_llm_picks_them():
    llm = FakeLlm(recommend(1, 2), recommend(1, 2, 3))
    runner = make_runner(graph_fakes(llm=llm))

    first = runner.run(session_state(), AgentRequest())
    second = runner.run(first.state, AgentRequest())

    assert _ids(first) == [1, 2]
    assert not set(_ids(second)) & {1, 2}
    assert len(second.picks) == 3


def test_answer_weights_reach_scoring():
    runner = make_runner(graph_fakes(llm=None))
    plain = runner.run(session_state(), AgentRequest())
    assert 1 in _ids(plain)

    weighted = runner.run(session_state(tag_weights={"ingredient:garlic": -1.0}), AgentRequest())
    assert 1 not in _ids(weighted)
    assert weighted.ctx.session_tag_weights == {"ingredient:garlic": -1.0}


def test_prompt_never_names_banned_favorites_or_banned_shown_dishes():
    llm = FakeLlm(recommend(5, 6, 7))
    fakes = graph_fakes(llm=llm)
    fakes.profile = ProfileData(
        favorites=[1, 3, 2],
        hard_prefs=[
            HardPref(type="banned_dish", value="1"),
            HardPref(type="banned_restaurant", value="4"),
            HardPref(type="hated_ingredient", value="peanut"),
        ],
        preferables=[
            Preferable(type="tag", value="ingredient:peanut", weight=1.0),
            Preferable(type="tag", value="dish_type:soup", weight=0.9),
            Preferable(type="tag", value="cuisine:italian", weight=0.8),
        ],
    )
    # 4 (banned restaurant) and 2 (hated ingredient) were shown before they became banned.
    state = session_state(shown=(4, 2, 8), excluded=frozenset({"dish_type:soup"}))

    result = make_runner(fakes).run(state, AgentRequest())

    text = _prompt_text(llm)
    for hidden in ("Margherita", "Luigi's", "Ramen", "Noodle Den", "Pad Thai", "peanut"):
        assert hidden not in text, hidden
    assert "Caesar Salad" in text  # an allowed favorite
    assert "Lasagna" in text  # an allowed shown dish
    liked = next(line for line in llm.calls[0].user.splitlines() if line.startswith("Liked"))
    assert "cuisine:italian" in liked
    assert "soup" not in liked
    assert result.source == "agent"


def test_tracer_records_one_generation_per_llm_call():
    llm = FakeLlm(intent(required=["weight:light"]), recommend(2, 3))
    tracer = RecordingTracer()
    fakes = graph_fakes(llm=llm)

    make_runner(fakes, tracer=tracer).run(session_state(), AgentRequest(free_text="light"))

    assert len(tracer.generations) == 2
    for gen in tracer.generations:
        assert gen.prompt_version == PROMPT_VERSION
        assert gen.model == "fake-model"
        assert gen.output is not None
        assert gen.usage == {"input": 11, "output": 7}
    for node in ("get_context", "parse_intent", "search_dishes", "agent", "validate", "respond"):
        assert node in tracer.spans


def test_failed_llm_call_is_still_one_generation():
    llm = FakeLlm(RuntimeError("boom"))
    tracer = RecordingTracer()

    result = make_runner(graph_fakes(llm=llm), tracer=tracer).run(session_state(), AgentRequest())

    assert result.source == "fallback"
    assert len(tracer.generations) == 1
    assert tracer.generations[0].prompt_version == PROMPT_VERSION


def test_spaced_model_tags_are_normalized_not_rephrase():
    raw = {
        "required_tags": ["temperature: hot_dish", "weight: light"],
        "excluded_tags": [],
        "preferred_tags": [],
    }
    both = {"temperature": ["hot_dish"], "weight": ["light"]}
    dishes = [
        dish(1, 1, [1.0, 0.0], tags=both),
        dish(2, 2, [0.9, 0.1], tags={"weight": ["light"]}),
        dish(3, 3, [0.5, 0.5], tags={"temperature": ["hot_dish"]}),
        dish(4, 4, [0.4, 0.6], tags=both),
    ]
    llm = FakeLlm(raw, recommend(1, 2, 3, 4))
    fakes = Fakes(snapshot=make_snapshot(dishes), llm=llm, embedder=FakeEmbedder(vector=(0.0, 1.0)))

    result = make_runner(fakes).run(
        session_state(), AgentRequest(free_text="something warm and not heavy")
    )

    assert [c.tool for c in llm.calls] == ["set_intent", "respond"]
    assert result.kind == "suggestions"
    assert result.state.required == frozenset({"temperature:hot_dish", "weight:light"})
    assert set(_ids(result)) <= {1, 4}
    assert _ids(result)
