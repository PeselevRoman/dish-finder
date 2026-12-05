"""Filter and score. STUB: replaced by the real implementation in Task 4."""

import numpy as np

from app.domain import Candidate, Context
from app.index import CatalogIndex

W_COSINE = 1.0
W_PREFERRED = 0.5
W_LONG_TERM = 0.3
W_NOVELTY = 0.0


def filter_mask(index: CatalogIndex, ctx: Context) -> np.ndarray:
    raise NotImplementedError("filter_mask lands in task 4")


def score_all(index: CatalogIndex, ctx: Context) -> np.ndarray:
    raise NotImplementedError("score_all lands in task 4")


def search(index: CatalogIndex, ctx: Context, limit: int = 10) -> list[Candidate]:
    raise NotImplementedError("search lands in task 4")
