import uuid

import pytest
from dish_common import UnavailableError
from dish_embeddings import EmbeddingError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import SessionEvent, SessionRow
from tests.conftest import GRAPH_DISHES, Api, FakeLlm, intent, recommend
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
    "agent_questions",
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
        q = select(SessionEvent).order_by(SessionEvent.id)
        events = list(s.scalars(q))
    return [e for e in events if type_ is None or e.type == type_]


def _post(api: Api, sid: str, body: dict | None = None):
    return api.client.post(f"/sessions/{sid}/suggestions", json=body)


def _answer(api: Api, sid: str, tag: str, answer: str):
    return api.client.post(f"/sessions/{sid}/answers", json={"tag": tag, "answer": answer})


def _ask(api: Api, sid: str) -> dict:
    r = _post(api, sid, {"ask": True})
    assert r.status_code == 200, r.text
    return r.json()


def test_empty_body_uses_fallback_without_llm(gapi):
    sid = _new(gapi)
    r = _post(gapi, sid)
    body = r.json()
    assert r.status_code == 200
    assert (body["kind"], body["source"], body["question"]) == ("suggestions", "fallback", None)
    assert [s["id"] for s in body["suggestions"]] == [1, 2]


def test_llm_failure_is_still_a_200_fallback(gapi):
    gapi.fakes.llm = FakeLlm(RuntimeError("boom"))
    sid = _new(gapi)
    r = _post(gapi, sid, {})
    assert r.status_code == 200
    assert r.json()["source"] == "fallback"


def test_scripted_llm_gives_agent_source_and_its_reasons(gapi):
    gapi.fakes.llm = FakeLlm(recommend((3, "fresh and light"), (1, "a classic")))
    sid = _new(gapi)
    body = _post(gapi, sid).json()
    assert body["source"] == "agent"
    assert {s["id"]: s["reason"] for s in body["suggestions"]} == {
        3: "fresh and light",
        1: "a classic",
    }
    ev = _events(gapi, "suggestions")[0]
    assert ev.payload == {"dish_ids": [3, 1], "source": "agent"}


def test_free_text_persists_tags_and_applies_to_next_request(gapi):
    gapi.fakes.llm = FakeLlm(intent(required=["weight:light"]))
    sid = _new(gapi)
    first = _post(gapi, sid, {"free_text": "something light"}).json()
    ids = [s["id"] for s in first["suggestions"]]
    assert set(ids) <= {2, 3, 5, 7}
    row = _row(gapi, sid)
    assert row.required_tags == ["weight:light"]
    assert row.intent_text == "something light"
    assert [e.payload for e in _events(gapi, "free_text")] == [{"text": "something light"}]
    second = _post(gapi, sid).json()
    ids2 = [s["id"] for s in second["suggestions"]]
    assert ids2 and set(ids2) <= {2, 3, 5, 7} and not set(ids) & set(ids2)


def test_response_reports_how_many_dishes_match_the_requirements(gapi):
    gapi.fakes.llm = FakeLlm(intent(required=["weight:light"]))
    sid = _new(gapi)
    first = _post(gapi, sid, {"free_text": "something light"}).json()
    assert (first["matching"], first["required_tags"]) == (4, ["weight:light"])
    # Shown dishes still count as matching: the count describes the requirements.
    second = _post(gapi, sid).json()
    assert second["matching"] == 4


def test_no_requirements_means_no_required_tags(gapi):
    body = _post(gapi, _new(gapi)).json()
    assert body["required_tags"] == [] and body["matching"] == len(GRAPH_DISHES)


def test_blank_free_text_is_ignored(gapi):
    gapi.fakes.llm = FakeLlm()
    sid = _new(gapi)
    r = _post(gapi, sid, {"free_text": "   "})
    assert r.status_code == 200
    assert [c.tool for c in gapi.fakes.llm.calls] == ["respond"]  # no set_intent call
    assert _events(gapi, "free_text") == []


def test_unmappable_free_text_is_rephrase_and_writes_nothing(gapi):
    gapi.fakes.llm = FakeLlm(RuntimeError("no"))
    sid = _new(gapi)
    before = _cols(gapi, sid)
    r = _post(gapi, sid, {"free_text": "gibberish"})
    body = r.json()
    assert r.status_code == 200
    assert body["kind"] == "rephrase"
    assert body["suggestions"] == [] and body["message"]
    assert _cols(gapi, sid) == before
    assert _events(gapi) == []


def test_free_text_without_llm_is_rephrase(gapi):
    sid = _new(gapi)
    assert _post(gapi, sid, {"free_text": "light please"}).json()["kind"] == "rephrase"


def test_ask_returns_question_without_marking_dishes_shown(gapi):
    gapi.fakes.llm = FakeLlm()
    sid = _new(gapi)
    body = _ask(gapi, sid)
    assert body["kind"] == "question"
    assert body["suggestions"] == [] and body["exhausted"] is False
    q = body["question"]
    assert q["tag"] and q["text"]
    row = _row(gapi, sid)
    assert row.pending_question == q["tag"]
    assert list(row.asked_tags) == [q["tag"]]
    assert list(row.shown_dish_ids) == []
    assert row.agent_questions == 0
    assert gapi.fakes.llm.calls == []
    assert [e.payload for e in _events(gapi, "question")] == [
        {"tag": q["tag"], "source": body["source"]}
    ]


def test_free_text_with_ask_parses_then_asks(gapi):
    gapi.fakes.llm = FakeLlm(intent(required=["weight:light"]))
    sid = _new(gapi)
    body = _post(gapi, sid, {"free_text": "light", "ask": True}).json()
    assert body["kind"] == "question"
    row = _row(gapi, sid)
    assert row.required_tags == ["weight:light"]
    assert row.pending_question == body["question"]["tag"]
    assert [c.tool for c in gapi.fakes.llm.calls] == ["set_intent"]
    assert len(_events(gapi, "free_text")) == 1


def test_answer_yes_returns_set_and_stores_weight(gapi):
    sid = _new(gapi)
    tag = _ask(gapi, sid)["question"]["tag"]
    r = _answer(gapi, sid, tag, "yes")
    body = r.json()
    assert r.status_code == 200, r.text
    assert body["kind"] == "suggestions" and body["suggestions"]
    row = _row(gapi, sid)
    assert row.pending_question is None
    assert row.tag_weights == {tag: 1.0}
    group, _, value = tag.partition(":")
    assert value in GRAPH_DISH_TAGS_BY_ID[body["suggestions"][0]["id"]].get(group, [])
    assert [e.payload for e in _events(gapi, "answer")] == [{"tag": tag, "answer": "yes"}]


def test_answer_no_demotes_the_tagged_dish(gapi):
    sid = _new(gapi)
    tag = _ask(gapi, sid)["question"]["tag"]
    body = _answer(gapi, sid, tag, "no").json()
    assert _row(gapi, sid).tag_weights == {tag: -1.0}
    group, _, value = tag.partition(":")
    first = body["suggestions"][0]["id"]
    assert value not in GRAPH_DISH_TAGS_BY_ID[first].get(group, [])


def test_answer_for_tag_not_pending_is_400(gapi):
    sid = _new(gapi)
    r = _answer(gapi, sid, "weight:light", "yes")
    assert r.status_code == 400 and r.json()["code"] == "VALIDATION"
    tag = _ask(gapi, sid)["question"]["tag"]
    other = "weight:light" if tag != "weight:light" else "weight:heavy"
    assert _answer(gapi, sid, other, "yes").status_code == 400


def test_answering_twice_is_400_the_second_time(gapi):
    sid = _new(gapi)
    tag = _ask(gapi, sid)["question"]["tag"]
    assert _answer(gapi, sid, tag, "yes").status_code == 200
    r = _answer(gapi, sid, tag, "yes")
    assert r.status_code == 400 and r.json()["code"] == "VALIDATION"


def test_bad_answer_bodies_are_422(gapi):
    sid = _new(gapi)
    assert _answer(gapi, sid, "weight:light", "maybe").status_code == 422
    assert _answer(gapi, sid, "nonsense", "yes").status_code == 422


def test_unknown_session_is_404_on_both_routes(gapi):
    sid = str(uuid.uuid4())
    assert _post(gapi, sid).status_code == 404
    assert _answer(gapi, sid, "weight:light", "yes").status_code == 404


def test_profile_down_is_503_and_nothing_is_written(gapi):
    sid = _new(gapi)
    tag = _ask(gapi, sid)["question"]["tag"]
    before = _cols(gapi, sid)
    n_events = len(_events(gapi))
    gapi.fakes.profile_down = True
    for r in (_post(gapi, sid), _post(gapi, sid, {"ask": True}), _answer(gapi, sid, tag, "yes")):
        assert r.status_code == 503 and r.json()["code"] == "UNAVAILABLE"
    assert _cols(gapi, sid) == before
    assert len(_events(gapi)) == n_events
    gapi.fakes.profile_down = False
    assert _answer(gapi, sid, tag, "yes").status_code == 200


def test_profile_down_on_fresh_session_is_503(gapi):
    sid = _new(gapi)
    gapi.fakes.profile_down = True
    assert _post(gapi, sid).status_code == 503


def test_free_text_over_300_chars_is_422(gapi):
    sid = _new(gapi)
    assert _post(gapi, sid, {"free_text": "x" * 301}).status_code == 422
    assert _post(gapi, sid, {"free_text": "x" * 300}).status_code == 200


def test_exhausted_with_ask_makes_no_llm_calls(gapi):
    gapi.fakes.llm = FakeLlm()
    gapi.fakes.snapshot = make_snapshot([])
    sid = _new(gapi)
    body = _post(gapi, sid, {"ask": True}).json()
    assert body["exhausted"] is True and body["suggestions"] == []
    assert body["message"] == (
        "No more dishes match right now. You can relax this session's preferences to see more."
    )
    assert gapi.fakes.llm.calls == []
    assert _events(gapi) == []


def test_exhausted_message_is_defined_once():
    from app import routes
    from app.agent import graph

    assert routes.EXHAUSTED_MESSAGE is graph.EXHAUSTED_MESSAGE


GRAPH_DISH_TAGS_BY_ID = {d["id"]: d["tags"] for d in GRAPH_DISHES}


def test_answer_then_agent_question_records_answer_and_question(gapi):
    sid = _new(gapi)
    tag = _ask(gapi, sid)["question"]["tag"]
    gapi.fakes.llm = FakeLlm({"action": "ask"})
    body = _answer(gapi, sid, tag, "yes").json()
    assert body["kind"] == "question"
    row = _row(gapi, sid)
    assert row.tag_weights == {tag: 1.0}
    assert row.pending_question == body["question"]["tag"] != tag
    assert [e.payload for e in _events(gapi, "answer")] == [{"tag": tag, "answer": "yes"}]
    assert len(_events(gapi, "question")) == 2


def test_only_a_question_the_agent_chose_is_skippable(gapi):
    sid = _new(gapi)
    asked = _ask(gapi, sid)["question"]
    assert asked["skippable"] is False  # the user pressed "Ask me a question"
    gapi.fakes.llm = FakeLlm({"action": "ask"})
    chosen = _post(gapi, _new(gapi)).json()
    assert chosen["kind"] == "question" and chosen["question"]["skippable"] is True


def test_skipping_a_question_records_no_weight_and_returns_dishes(gapi):
    sid = _new(gapi)
    tag = _ask(gapi, sid)["question"]["tag"]
    gapi.fakes.llm = FakeLlm({"action": "ask"})  # even if the agent wants to ask again
    r = _answer(gapi, sid, tag, "skip")
    body = r.json()
    assert r.status_code == 200, r.text
    assert body["kind"] == "suggestions" and body["suggestions"]
    row = _row(gapi, sid)
    assert row.pending_question is None
    assert row.tag_weights == {}
    assert tag in row.asked_tags  # never asked again
    assert [e.payload for e in _events(gapi, "answer")] == [{"tag": tag, "answer": "skip"}]


def test_answer_with_nothing_left_is_exhausted_but_recorded(gapi):
    sid = _new(gapi)
    tag = "weight:light"
    with Session(gapi.engine) as db:
        row = db.get(SessionRow, uuid.UUID(sid))
        row.pending_question = tag
        row.shown_dish_ids = [d["id"] for d in GRAPH_DISHES]
        db.commit()
    body = _answer(gapi, sid, tag, "no").json()
    assert body["exhausted"] is True and body["suggestions"] == []
    row = _row(gapi, sid)
    assert row.tag_weights == {tag: -1.0}
    assert row.pending_question is None
    assert [e.payload for e in _events(gapi, "answer")] == [{"tag": tag, "answer": "no"}]


def test_embedder_is_bounded_and_lazy():
    from app.deps import build_embedder
    from app.settings import Settings

    made = []

    class Client:
        def invoke_model(self, **kw):
            raise RuntimeError("no network in tests")

    def factory(service, region_name, config):
        made.append((service, region_name, config))
        return Client()

    s = Settings(
        bedrock_llm_model_id="m",
        aws_region="eu-west-1",
        embed_timeout_seconds=0.8,
        agent_timeout_seconds=2.5,
    )
    emb = build_embedder(s, factory)
    assert made == []  # nothing built until first use
    with pytest.raises(EmbeddingError):
        emb.embed_query("x")
    ((service, region, config),) = made
    assert (service, region) == ("bedrock-runtime", "eu-west-1")
    assert config.read_timeout == 0.8 and config.connect_timeout == 1.0
    assert config.retries["max_attempts"] == 0
    with pytest.raises(EmbeddingError):
        emb.embed_query("y")
    assert len(made) == 1


def test_real_runner_uses_the_bounded_lazy_embedder(monkeypatch):
    import boto3
    from dish_embeddings.bedrock_provider import BedrockEmbeddingProvider

    from app import deps

    def boom(*a, **k):
        raise AssertionError("boto client constructed")

    monkeypatch.setattr(boto3, "client", boom)
    monkeypatch.setenv("BEDROCK_LLM_MODEL_ID", "some-model")
    monkeypatch.setenv("AGENT_TIMEOUT_SECONDS", "2.25")
    monkeypatch.setenv("EMBED_TIMEOUT_SECONDS", "1.75")
    deps.get_settings.cache_clear()
    deps.get_agent_runner.cache_clear()
    try:
        embedder = deps.get_agent_runner()._deps.embedder
        assert isinstance(embedder, BedrockEmbeddingProvider)
        client = embedder._client
        assert isinstance(client, deps._LazyBedrockClient)  # boto3.client was not called
        made = []

        def factory(service, region_name, config):
            made.append(config)
            raise RuntimeError("stop")

        client._factory = factory
        with pytest.raises(EmbeddingError):
            embedder.embed_query("x")
        assert made[0].read_timeout == 1.75
        assert made[0].retries["max_attempts"] == 0
    finally:
        deps.get_settings.cache_clear()
        deps.get_agent_runner.cache_clear()


def test_unavailable_graph_on_answers_leaves_answer_pending(gapi, monkeypatch):
    from app.agent.graph import AgentRunner

    sid = _new(gapi)
    tag = _ask(gapi, sid)["question"]["tag"]
    before, n = _cols(gapi, sid), len(_events(gapi))

    def down(self, state, request):
        raise UnavailableError("down")

    monkeypatch.setattr(AgentRunner, "run", down)
    r = _answer(gapi, sid, tag, "yes")
    assert r.status_code == 503
    assert _cols(gapi, sid) == before and len(_events(gapi)) == n
    assert before["pending_question"] == tag


def test_exhausted_suggestions_writes_nothing(gapi):
    sid = _new(gapi)
    with Session(gapi.engine) as db:
        db.get(SessionRow, uuid.UUID(sid)).shown_dish_ids = [d["id"] for d in GRAPH_DISHES]
        db.commit()
    before = _cols(gapi, sid)
    body = _post(gapi, sid).json()
    assert body["exhausted"] is True
    assert _cols(gapi, sid) == before and _events(gapi) == []
