"""NumPy catalog index. STUB: replaced by the real implementation in Task 3."""

from dataclasses import dataclass

import numpy as np


@dataclass
class DishMeta:
    name: str
    description: str | None
    restaurant_name: str
    price: float | None
    tags: dict[str, list[str]]


class CatalogIndex:
    version: str
    embedding_model: str | None
    dimensions: int | None
    dish_ids: np.ndarray
    restaurant_ids: np.ndarray
    embeddings: np.ndarray
    tags: np.ndarray
    tag_columns: dict[str, int]
    meta: dict[int, DishMeta]

    @classmethod
    def from_snapshot(cls, payload: dict) -> "CatalogIndex":
        raise NotImplementedError("CatalogIndex.from_snapshot lands in task 3")

    def row_of(self, dish_id: int) -> int | None:
        raise NotImplementedError

    def tag_column(self, tag: str) -> int | None:
        raise NotImplementedError

    @property
    def size(self) -> int:
        raise NotImplementedError
