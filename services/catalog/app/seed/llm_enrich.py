"""Claude-on-Bedrock dish enrichment with per-dish and per-batch rule fallback.

The Bedrock client is injected (no boto3 import here); the model id is a constructor
argument. Nothing raises to the caller: any failure falls back to `fallback.enrich`.
"""

import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from dish_common.vocabulary import DishType, Temperature, Weight
from pydantic import BaseModel, ValidationError

from app.seed.enrich import Enricher, Enrichment
from app.seed.rows import RawDish

logger = logging.getLogger(__name__)


class _Entry(BaseModel):
    id: int
    temperature: Temperature
    weight: Weight | None
    dish_type: DishType


def _values(enum: Any) -> str:
    return ", ".join(m.value for m in enum)


def _system_prompt() -> str:
    return (
        "You classify restaurant dishes. For each dish return an object with the keys "
        '"id", "temperature", "weight" and "dish_type".\n'
        f"temperature must be one of: {_values(Temperature)}.\n"
        f"weight must be one of: {_values(Weight)}, or null if unclear.\n"
        "weight must be null for dessert dishes.\n"
        f"dish_type must be one of: {_values(DishType)}.\n"
        "Respond with ONLY a JSON array of these objects, one per dish, and nothing else."
    )


def _dish_block(dish: RawDish) -> str:
    return (
        f"id: {dish.dish_id}\n"
        f"name: {dish.dish_name}\n"
        f"cuisine: {dish.cuisine}\n"
        f"description: {dish.description}\n"
        f"ingredients: {dish.ingredients}"
    )


def _extract_array(text: str) -> list | None:
    """First JSON array found in `text` (tolerates code fences and surrounding prose)."""
    decoder = json.JSONDecoder()
    pos = text.find("[")
    while pos != -1:
        try:
            value, _ = decoder.raw_decode(text, pos)
        except ValueError:
            value = None
        if isinstance(value, list):
            return value
        pos = text.find("[", pos + 1)
    return None


class BedrockEnricher:
    def __init__(
        self,
        client: Any,
        model_id: str,
        fallback: Enricher,
        batch_size: int = 10,
        max_workers: int = 4,
    ) -> None:
        self._client = client
        self._model_id = model_id
        self._fallback = fallback
        self._batch_size = max(1, batch_size)
        self._max_workers = max(1, max_workers)
        self._lock = threading.Lock()
        self.fallback_count = 0

    def enrich(self, dish: RawDish) -> Enrichment:
        return self.enrich_many([dish])[dish.dish_id]

    def enrich_many(self, dishes: list[RawDish]) -> dict[int, Enrichment]:
        batches = [
            dishes[i : i + self._batch_size] for i in range(0, len(dishes), self._batch_size)
        ]
        if not batches:
            return {}
        with ThreadPoolExecutor(max_workers=self._max_workers) as pool:
            results = list(pool.map(self._run_batch, batches))
        merged: dict[int, Enrichment] = {}
        fallbacks = 0
        for result, used_fallback in results:
            merged.update(result)
            fallbacks += used_fallback
        with self._lock:
            self.fallback_count += fallbacks
        return merged

    def _run_batch(self, batch: list[RawDish]) -> tuple[dict[int, Enrichment], int]:
        parsed = self._call(batch)
        out: dict[int, Enrichment] = {}
        used = 0
        for dish in batch:
            got = parsed.get(dish.dish_id)
            if got is None:
                got = self._fallback.enrich(dish)
                used += 1
            out[dish.dish_id] = got
        return out, used

    def _call(self, batch: list[RawDish]) -> dict[int, Enrichment]:
        try:
            response = self._client.converse(
                modelId=self._model_id,
                system=[{"text": _system_prompt()}],
                messages=[
                    {
                        "role": "user",
                        "content": [{"text": "Dishes:\n\n" + "\n\n".join(map(_dish_block, batch))}],
                    }
                ],
                inferenceConfig={"maxTokens": 800, "temperature": 0},
            )
            text = "".join(
                part.get("text", "") for part in response["output"]["message"]["content"]
            )
        except Exception as exc:  # noqa: BLE001 - any client failure falls back to rules
            logger.warning("Bedrock enrichment batch failed: %s", type(exc).__name__)
            return {}
        items = _extract_array(text)
        if items is None:
            logger.warning("Bedrock enrichment batch failed: unparseable response")
            return {}
        wanted = {d.dish_id for d in batch}
        parsed: dict[int, Enrichment] = {}
        for item in items:
            try:
                entry = _Entry.model_validate(item)
            except ValidationError:
                continue
            if entry.id in wanted and entry.id not in parsed:
                weight = None if entry.dish_type == DishType("dessert") else entry.weight
                parsed[entry.id] = Enrichment(entry.temperature, weight, entry.dish_type)
        return parsed
