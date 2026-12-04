import io
import json
import math
import subprocess
import sys
import time

import pytest

from dish_embeddings.bedrock_provider import BedrockEmbeddingProvider
from dish_embeddings.fake import FakeEmbeddingProvider
from dish_embeddings.provider import EmbeddingError


class StubClient:
    def __init__(self, dimensions=4, error=None, delay=False, payload=None):
        self.calls = []
        self.dimensions = dimensions
        self.error = error
        self.delay = delay
        self.payload = payload

    def invoke_model(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        text = json.loads(kwargs["body"])["inputText"]
        if self.delay:
            time.sleep(max(0.0, 0.3 - 0.01 * len(text)))
        if self.payload is not None:
            return {"body": io.BytesIO(json.dumps(self.payload).encode())}
        vec = [float(len(text))] + [0.0] * (self.dimensions - 1)
        return {"body": io.BytesIO(json.dumps({"embedding": vec}).encode())}


def test_fake_is_deterministic():
    p = FakeEmbeddingProvider()
    assert p.embed_query("pasta") == p.embed_query("pasta")
    assert p.embed_documents(["a", "b"]) == [p.embed_query("a"), p.embed_query("b")]


def test_fake_vectors_are_unit_length_with_requested_dimensions():
    v = FakeEmbeddingProvider(dimensions=64).embed_query("soup")
    assert len(v) == 64
    assert math.isclose(math.sqrt(sum(x * x for x in v)), 1.0, rel_tol=1e-9)


def test_fake_different_texts_differ():
    p = FakeEmbeddingProvider()
    assert p.embed_query("soup") != p.embed_query("salad")


def test_bedrock_request_body_and_model_id():
    client = StubClient()
    p = BedrockEmbeddingProvider(client=client, dimensions=4)
    assert p.model_id == "amazon.titan-embed-text-v2:0"
    p.embed_query("hello")
    call = client.calls[0]
    assert call["modelId"] == "amazon.titan-embed-text-v2:0"
    assert call["contentType"] == "application/json"
    assert call["accept"] == "application/json"
    assert json.loads(call["body"]) == {"inputText": "hello", "dimensions": 4, "normalize": True}


def test_bedrock_embed_documents_preserves_input_order():
    # earlier (shorter) texts sleep longer, so completion order is the reverse of input order
    texts = ["x" * n for n in range(1, 25)]
    p = BedrockEmbeddingProvider(client=StubClient(delay=True), dimensions=4, max_workers=24)
    out = p.embed_documents(texts)
    assert [v[0] for v in out] == [float(len(t)) for t in texts]


def test_bedrock_wrong_dimension_raises_embedding_error():
    p = BedrockEmbeddingProvider(client=StubClient(dimensions=3), dimensions=4)
    with pytest.raises(EmbeddingError):
        p.embed_query("hello")


def test_bedrock_client_error_raises_embedding_error():
    p = BedrockEmbeddingProvider(client=StubClient(error=RuntimeError("boom")), dimensions=4)
    with pytest.raises(EmbeddingError):
        p.embed_query("hello")
    with pytest.raises(EmbeddingError):
        p.embed_documents(["a", "b"])


def test_importing_provider_needs_no_aws_credentials():
    code = "import dish_embeddings.bedrock_provider as m; m.BedrockEmbeddingProvider(); print('ok')"
    env = {"PATH": "", "PYTHONPATH": "src"}
    r = subprocess.run(
        [sys.executable, "-c", code], check=False, capture_output=True, text=True, env=env
    )
    assert r.returncode == 0, r.stderr


@pytest.mark.live
def test_live_titan_similarity():
    p = BedrockEmbeddingProvider()
    a, b, c = p.embed_documents(
        ["spicy chicken curry", "hot chicken masala", "quarterly tax filing deadline"]
    )
    assert len(a) == 1024

    def cos(u, v):
        return sum(x * y for x, y in zip(u, v, strict=True))

    assert cos(a, b) > cos(a, c)


def test_bedrock_null_embedding_raises_embedding_error():
    p = BedrockEmbeddingProvider(client=StubClient(payload={"embedding": None}), dimensions=4)
    with pytest.raises(EmbeddingError):
        p.embed_query("hello")


def test_bedrock_default_client_created_once_for_many_texts(monkeypatch):
    import boto3

    created = []

    def fake_client(*args, **kwargs):
        created.append(1)
        return StubClient()

    monkeypatch.setattr(boto3, "client", fake_client)
    p = BedrockEmbeddingProvider(dimensions=4, max_workers=8)
    p.embed_documents([f"t{i}" for i in range(16)])
    assert len(created) == 1


@pytest.mark.parametrize(
    ("arg", "env", "expected"),
    [("eu-west-1", "us-east-1", "eu-west-1"), (None, "us-east-1", "us-east-1"), (None, None, None)],
)
def test_bedrock_client_region(monkeypatch, arg, env, expected):
    import boto3

    seen = {}
    monkeypatch.setattr(boto3, "client", lambda *a, **kw: seen.update(kw) or object())
    monkeypatch.delenv("AWS_REGION", raising=False)
    if env:
        monkeypatch.setenv("AWS_REGION", env)
    BedrockEmbeddingProvider(region_name=arg)._get_client()
    assert seen["region_name"] == expected
