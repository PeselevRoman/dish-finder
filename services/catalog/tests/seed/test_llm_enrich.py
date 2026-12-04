import json
import logging

from dish_common.vocabulary import DishType, Temperature, Weight

from app.seed.enrich import Enrichment, RuleEnricher
from app.seed.llm_enrich import BedrockEnricher

from .conftest import make_dish


def _resp(text: str) -> dict:
    return {
        "output": {"message": {"role": "assistant", "content": [{"text": text}]}},
        "stopReason": "end_turn",
        "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
    }


class StubClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def converse(self, **kwargs):
        self.calls.append(kwargs)
        r = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(r, Exception):
            raise r
        return r


def _entry(i, temperature="hot_dish", weight="heavy", dish_type="curry"):
    return {"id": i, "temperature": temperature, "weight": weight, "dish_type": dish_type}


def _enricher(client, **kw):
    return BedrockEnricher(client, "test-model", RuleEnricher(), **kw)


def test_valid_batch_response_is_parsed_into_enrichments():
    dishes = [make_dish(1), make_dish(2)]
    text = json.dumps([_entry(1), _entry(2, "cold_dish", None, "salad")])
    client = StubClient([_resp(text)])
    out = _enricher(client).enrich_many(dishes)
    assert out[1] == Enrichment(Temperature("hot_dish"), Weight("heavy"), DishType("curry"))
    assert out[2] == Enrichment(Temperature("cold_dish"), None, DishType("salad"))
    call = client.calls[0]
    assert call["modelId"] == "test-model"
    # Newer Claude models on Bedrock reject `temperature` ("deprecated for this model"):
    # it must not be sent, so only maxTokens is configured.
    assert call["inferenceConfig"] == {"maxTokens": 800}
    assert "temperature" not in call["inferenceConfig"]


def test_fenced_json_with_surrounding_text_is_accepted():
    text = "Here you go:\n```json\n" + json.dumps([_entry(1)]) + "\n```\nDone."
    enricher = _enricher(StubClient([_resp(text)]))
    out = enricher.enrich_many([make_dish(1)])
    assert out[1].dish_type == DishType("curry")
    assert enricher.fallback_count == 0


def test_invalid_vocabulary_value_falls_back_to_rules_for_that_dish():
    dishes = [make_dish(1), make_dish(2, dish_name="Caesar Salad")]
    text = json.dumps([_entry(1, dish_type="spaceship"), _entry(2, "cold_dish", "light", "salad")])
    enricher = _enricher(StubClient([_resp(text)]))
    out = enricher.enrich_many(dishes)
    assert out[1] == RuleEnricher().enrich(dishes[0])
    assert out[2].dish_type == DishType("salad")
    assert enricher.fallback_count == 1


def test_missing_dish_in_batch_response_falls_back():
    dishes = [make_dish(1), make_dish(2)]
    enricher = _enricher(StubClient([_resp(json.dumps([_entry(1)]))]))
    out = enricher.enrich_many(dishes)
    assert out[2] == RuleEnricher().enrich(dishes[1])
    assert enricher.fallback_count == 1


def test_duplicate_id_uses_first_valid_entry():
    text = json.dumps([_entry(1, dish_type="bogus"), _entry(1, dish_type="soup"), _entry(1)])
    out = _enricher(StubClient([_resp(text)])).enrich_many([make_dish(1)])
    assert out[1].dish_type == DishType("soup")


def test_malformed_json_falls_back_for_whole_batch():
    dishes = [make_dish(1), make_dish(2)]
    enricher = _enricher(StubClient([_resp("not json at all")]))
    out = enricher.enrich_many(dishes)
    assert out == {d.dish_id: RuleEnricher().enrich(d) for d in dishes}
    assert enricher.fallback_count == 2


def test_client_exception_falls_back_for_whole_batch_and_counts(caplog):
    dishes = [make_dish(1), make_dish(2), make_dish(3)]
    enricher = _enricher(StubClient([RuntimeError("secret prompt text")]))
    with caplog.at_level(logging.WARNING):
        out = enricher.enrich_many(dishes)
    assert set(out) == {1, 2, 3}
    assert enricher.fallback_count == 3
    assert len(caplog.records) == 1
    assert "RuntimeError" in caplog.text
    assert "secret prompt text" not in caplog.text


def test_batches_dishes_in_groups_of_batch_size():
    dishes = [make_dish(i) for i in range(1, 8)]
    client = StubClient([_resp("[]")])
    enricher = _enricher(client, batch_size=3, max_workers=1)
    out = enricher.enrich_many(dishes)
    assert len(client.calls) == 3
    assert sorted(out) == list(range(1, 8))
    assert enricher.fallback_count == 7


def test_fallback_count_is_correct_under_concurrency():
    dishes = [make_dish(i) for i in range(1, 41)]
    enricher = _enricher(StubClient([RuntimeError("x")]), batch_size=1, max_workers=8)
    out = enricher.enrich_many(dishes)
    assert len(out) == 40
    assert enricher.fallback_count == 40


def test_enrich_single_dish():
    out = _enricher(StubClient([_resp(json.dumps([_entry(5, "cold_dish", "light", "salad")]))]))
    assert out.enrich(make_dish(5)).dish_type == DishType("salad")


def test_prompt_lists_only_allowed_vocabulary_values():
    client = StubClient([_resp("[]")])
    _enricher(client).enrich_many([make_dish(7, dish_name="Odd Dish", ingredients="kale, rice")])
    call = client.calls[0]
    text = json.dumps(call["messages"]) + json.dumps(call.get("system", ""))
    for enum in (Temperature, Weight, DishType):
        for member in enum:
            assert member.value in text
    assert "Odd Dish" in text and "kale, rice" in text and "Italian" in text
    assert "7" in text
    assert "dessert_x" not in text
    assert call["messages"][0]["role"] == "user"


def test_dessert_gets_no_weight_even_if_claude_returns_one():
    out = _enricher(StubClient([_resp(json.dumps([_entry(5, "cold_dish", "heavy", "dessert")]))]))
    got = out.enrich(make_dish(5))
    assert got.dish_type == DishType("dessert")
    assert got.weight is None


def test_prompt_states_the_dessert_no_weight_rule():
    client = StubClient([_resp("[]")])
    _enricher(client).enrich_many([make_dish(7)])
    assert "weight must be null for dessert" in client.calls[0]["system"][0]["text"]


def _client_error(code, message="boom"):
    from botocore.exceptions import ClientError

    return ClientError({"Error": {"Code": code, "Message": message}}, "Converse")


def test_client_error_logs_code_and_message_once_per_code(caplog):
    dishes = [make_dish(i) for i in range(1, 6)]
    err = _client_error("ValidationException", "on-demand throughput isn't supported " + "x" * 400)
    enricher = _enricher(StubClient([err]), batch_size=1, max_workers=1)
    with caplog.at_level(logging.WARNING):
        enricher.enrich_many(dishes)
    assert len(caplog.records) == 1
    assert "ValidationException" in caplog.text
    assert "on-demand throughput isn't supported" in caplog.text
    assert "x" * 300 not in caplog.text  # message truncated to 300 chars
    assert enricher.first_error.startswith("ValidationException: on-demand")
    assert len(enricher.first_error) <= len("ValidationException: ") + 300


def test_each_distinct_code_is_logged_once(caplog):
    client = StubClient([_client_error("AccessDeniedException"), _client_error("OtherException")])
    enricher = _enricher(client, batch_size=1, max_workers=1)
    with caplog.at_level(logging.WARNING):
        enricher.enrich_many([make_dish(i) for i in range(1, 6)])
    assert caplog.text.count("AccessDeniedException") == 1
    assert enricher.first_error.startswith("AccessDeniedException")


def test_throttling_is_logged_but_not_remembered_as_first_error(caplog):
    enricher = _enricher(StubClient([_client_error("ThrottlingException", "slow down")]))
    with caplog.at_level(logging.WARNING):
        enricher.enrich_many([make_dish(1)])
    assert "ThrottlingException" in caplog.text
    assert enricher.first_error is None
    assert enricher.fallback_count == 1


def test_first_error_is_none_without_failures():
    enricher = _enricher(StubClient([_resp(json.dumps([_entry(1)]))]))
    enricher.enrich_many([make_dish(1)])
    assert enricher.first_error is None
