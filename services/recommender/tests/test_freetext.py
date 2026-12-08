from types import SimpleNamespace

import numpy as np
import pytest
from dish_embeddings import EmbeddingError, FakeEmbeddingProvider

from app.agent.freetext import (
    FREE_TEXT_BLEND,
    blend_want,
    embed_text,
    failure_reason,
    merge_intent,
)
from app.agent.parse import Intent
from app.domain import SessionTags


def _index(model="fake-hash-v1", dims=8):
    return SimpleNamespace(embedding_model=model, dimensions=dims)


def _tags(req=(), exc=(), pref=()):
    return SessionTags(frozenset(req), frozenset(exc), frozenset(pref))


def _intent(req=(), exc=(), pref=()):
    return Intent(frozenset(req), frozenset(exc), frozenset(pref))


def test_blend_none_old_normalizes_text():
    out = blend_want(None, np.array([3.0, 4.0], dtype=np.float32))
    assert out.dtype == np.float32
    assert np.allclose(out, [0.6, 0.8])


def test_blend_old_plus_text_direction_and_norm():
    old = np.array([1.0, 0.0], dtype=np.float32)
    text = np.array([0.0, 1.0], dtype=np.float32)
    out = blend_want(old, text)
    assert FREE_TEXT_BLEND == 1.0
    assert np.isclose(np.linalg.norm(out), 1.0)
    assert np.allclose(out, [2**-0.5, 2**-0.5])


def test_blend_zero_result_is_none():
    old = np.array([1.0, 0.0], dtype=np.float32)
    assert blend_want(old, np.array([-1.0, 0.0], dtype=np.float32)) is None
    assert blend_want(None, np.zeros(2, dtype=np.float32)) is None


def test_blend_non_finite_is_none():
    assert blend_want(None, np.array([np.nan, 1.0], dtype=np.float32)) is None


def test_embed_text_happy_path():
    out = embed_text(FakeEmbeddingProvider(dimensions=8), _index(), "spicy noodles")
    assert out.shape == (8,)
    assert out.dtype == np.float32


def test_embed_text_none_embedder():
    assert embed_text(None, _index(), "x") is None


def test_embed_text_model_mismatch():
    assert embed_text(FakeEmbeddingProvider(dimensions=8), _index(model="other"), "x") is None


def test_embed_text_dimension_mismatch():
    assert embed_text(FakeEmbeddingProvider(dimensions=8), _index(dims=4), "x") is None


class _Raising:
    model_id = "fake-hash-v1"
    dimensions = 8

    def __init__(self, exc):
        self.exc = exc

    def embed_query(self, text):
        raise self.exc


@pytest.mark.parametrize("exc", [EmbeddingError("boom"), Exception("boom")])
def test_embed_text_swallows_errors_without_logging_text(exc, caplog):
    with caplog.at_level("WARNING"):
        assert embed_text(_Raising(exc), _index(), "secret text") is None
    assert "secret text" not in caplog.text
    assert caplog.records


class _Fixed:
    model_id = "fake-hash-v1"
    dimensions = 2

    def __init__(self, vec):
        self.vec = vec

    def embed_query(self, text):
        return self.vec


def test_embed_text_nan_vector():
    assert embed_text(_Fixed([float("nan"), 1.0]), _index(dims=2), "x") is None


def test_embed_text_wrong_length_vector():
    assert embed_text(_Fixed([1.0, 0.0, 0.0]), _index(dims=2), "x") is None


def test_merge_intent_union():
    out = merge_intent(_tags({"a"}, {"b"}, {"c"}), _intent({"d"}, {"e"}, {"f"}))
    assert out == _tags({"a", "d"}, {"b", "e"}, {"c", "f"})


def test_merge_intent_conflict_with_existing_excluded():
    assert merge_intent(_tags(exc={"nuts"}), _intent(req={"nuts"})) is None


def test_merge_intent_conflict_with_existing_required():
    assert merge_intent(_tags(req={"nuts"}), _intent(exc={"nuts"})) is None


def test_merge_intent_required_already_preferred_ok():
    out = merge_intent(_tags(pref={"spicy"}), _intent(req={"spicy"}))
    assert out is not None and "spicy" in out.required


@pytest.mark.parametrize(
    ("old", "text"),
    [
        (np.ones(3), np.ones(2)),
        (np.ones(1), np.ones(2)),
        (np.ones((2, 2)), np.ones((2, 2))),
        (np.ones(2), np.ones((2, 2))),
        (np.array([np.inf, 1.0]), np.ones(2)),
        (np.array([np.nan, 1.0]), np.ones(2)),
    ],
)
def test_blend_rejects_bad_shapes_and_non_finite_old(old, text):
    assert blend_want(old.astype(np.float32), text.astype(np.float32)) is None


class _BadAttr:
    dimensions = 8

    @property
    def model_id(self):
        raise RuntimeError("boom")

    def embed_query(self, text):
        return [0.0] * 8


def test_embed_text_model_id_property_raises():
    assert embed_text(_BadAttr(), _index(), "x") is None


def test_embed_text_mismatch_logs_warning_without_text(caplog):
    with caplog.at_level("WARNING"):
        assert embed_text(FakeEmbeddingProvider(dimensions=8), _index(model="o"), "secret") is None
    assert caplog.records and "secret" not in caplog.text


def test_failure_reason_names_the_cause_and_error_code_not_the_message():
    class ClientError(Exception):
        def __init__(self):
            super().__init__("secret request detail")
            self.response = {"Error": {"Code": "ThrottlingException", "Message": "secret"}}

    try:
        try:
            raise ClientError()
        except ClientError as inner:
            raise RuntimeError("Bedrock embedding request failed: secret request detail") from inner
    except RuntimeError as outer:
        reason = failure_reason(outer)
    assert reason == "RuntimeError <- ClientError <- ThrottlingException"
    assert "secret" not in reason


def test_embed_text_logs_the_failure_reason_without_the_text(caplog):
    class Boom(FakeEmbeddingProvider):
        def embed_query(self, text):
            raise ValueError("leaks: " + text)

    with caplog.at_level("WARNING"):
        assert embed_text(Boom(dimensions=8), _index(), "my private wish") is None
    assert "ValueError" in caplog.text
    assert "my private wish" not in caplog.text
