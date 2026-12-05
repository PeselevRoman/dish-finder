"""NumPy catalog index built from Catalog's /snapshot payload."""

from dataclasses import dataclass

import numpy as np
from pydantic import BaseModel, ValidationError

from app.tags import tag


class _SnapshotDish(BaseModel):
    id: int
    restaurant_id: int
    name: str
    description: str | None
    price: float
    restaurant_name: str
    tags: dict[str, list[str]]
    embedding: list[float]


class _Snapshot(BaseModel):
    version: str
    embedding_model: str | None
    dimensions: int | None
    dishes: list[_SnapshotDish]


@dataclass
class DishMeta:
    name: str
    description: str | None
    restaurant_name: str
    price: float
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
        try:
            snap = _Snapshot.model_validate(payload)
        except ValidationError as exc:
            raise ValueError(f"malformed snapshot: {exc}") from exc

        dishes = sorted(snap.dishes, key=lambda d: d.id)
        if len({d.id for d in dishes}) != len(dishes):
            raise ValueError("malformed snapshot: duplicate dish ids")
        if dishes and snap.dimensions is None:
            raise ValueError("malformed snapshot: dishes present but dimensions is null")
        dims = snap.dimensions if dishes else 0
        if any(len(d.embedding) != dims for d in dishes):
            raise ValueError("malformed snapshot: embedding length differs from dimensions")

        n = len(dishes)
        embeddings = np.zeros((n, dims), dtype=np.float32)
        if n:
            embeddings[:] = np.array([d.embedding for d in dishes], dtype=np.float32)
            if not np.isfinite(embeddings).all():
                raise ValueError("malformed snapshot: non-finite embedding value")
            norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
            np.divide(embeddings, norms, out=embeddings, where=norms > 0)

        names = sorted({tag(g, v) for d in dishes for g, values in d.tags.items() for v in values})
        tag_columns = {t: i for i, t in enumerate(names)}
        tags = np.zeros((n, len(names)), dtype=bool)
        for row, d in enumerate(dishes):
            for g, values in d.tags.items():
                for v in values:
                    tags[row, tag_columns[tag(g, v)]] = True

        idx = cls()
        idx.version = snap.version
        idx.embedding_model = snap.embedding_model
        idx.dimensions = snap.dimensions
        idx.dish_ids = np.array([d.id for d in dishes], dtype=np.int64)
        idx.restaurant_ids = np.array([d.restaurant_id for d in dishes], dtype=np.int64)
        idx.embeddings = embeddings
        idx.tags = tags
        idx.tag_columns = tag_columns
        idx.meta = {
            d.id: DishMeta(d.name, d.description, d.restaurant_name, d.price, d.tags)
            for d in dishes
        }
        idx._row = {d.id: i for i, d in enumerate(dishes)}
        return idx

    def row_of(self, dish_id: int) -> int | None:
        return self._row.get(dish_id)

    def tag_column(self, tag: str) -> int | None:
        return self.tag_columns.get(tag)

    @property
    def size(self) -> int:
        return len(self.dish_ids)
