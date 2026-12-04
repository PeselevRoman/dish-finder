from typing import Protocol


class EmbeddingError(Exception):
    """Raised when an embedding request fails or returns an unexpected result."""


class EmbeddingProvider(Protocol):
    model_id: str
    dimensions: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...
