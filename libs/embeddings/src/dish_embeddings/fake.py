import hashlib
import math
import random


class FakeEmbeddingProvider:
    """Deterministic hash-based unit vectors for keyless runs and tests."""

    model_id = "fake-hash-v1"

    def __init__(self, dimensions: int = 1024) -> None:
        self.dimensions = dimensions

    def embed_query(self, text: str) -> list[float]:
        seed = int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")
        rng = random.Random(seed)
        vec = [rng.gauss(0.0, 1.0) for _ in range(self.dimensions)]
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(t) for t in texts]
