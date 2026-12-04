import json
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from dish_embeddings.provider import EmbeddingError


class BedrockEmbeddingProvider:
    """Amazon Titan Text Embeddings V2 via Bedrock runtime."""

    model_id = "amazon.titan-embed-text-v2:0"

    def __init__(
        self,
        client: Any = None,
        dimensions: int = 1024,
        max_workers: int = 8,
        region_name: str | None = None,
    ) -> None:
        self._client = client
        self._region_name = region_name
        self.dimensions = dimensions
        self.max_workers = max_workers

    def _get_client(self) -> Any:
        if self._client is None:
            import boto3
            from botocore.config import Config

            self._client = boto3.client(
                "bedrock-runtime",
                region_name=self._region_name or os.environ.get("AWS_REGION") or None,
                config=Config(retries={"mode": "adaptive", "max_attempts": 5}),
            )
        return self._client

    def _embed(self, text: str) -> list[float]:
        try:
            response = self._get_client().invoke_model(
                modelId=self.model_id,
                contentType="application/json",
                accept="application/json",
                body=json.dumps(
                    {"inputText": text, "dimensions": self.dimensions, "normalize": True}
                ),
            )
            vector = json.loads(response["body"].read())["embedding"]
        except Exception as exc:
            raise EmbeddingError(f"Bedrock embedding request failed: {exc}") from exc
        if not isinstance(vector, list):
            raise EmbeddingError("Bedrock response 'embedding' is not a list")
        if len(vector) != self.dimensions:
            raise EmbeddingError(f"expected {self.dimensions} dimensions, got {len(vector)}")
        return vector

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        self._get_client()  # resolve once before workers start (client creation is not thread-safe)
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            return list(pool.map(self._embed, texts))
