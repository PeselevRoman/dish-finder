"""Filter then score: vectorized eligibility mask and linear scoring over the catalog."""

import numpy as np

from app.domain import Candidate, Context
from app.index import CatalogIndex
from app.tags import tag

W_COSINE = 1.0
W_PREFERRED = 0.5
W_LONG_TERM = 0.3
W_SESSION_TAGS = 0.5
W_NOVELTY = 0.0
SHORTLIST_SIZE = 10


def _columns(index: CatalogIndex, tags) -> list[int]:
    return [c for t in tags if (c := index.tag_column(t)) is not None]


def filter_mask(index: CatalogIndex, ctx: Context) -> np.ndarray:
    ex, st = ctx.exclusions, ctx.session_tags
    mask = np.ones(index.size, dtype=bool)
    if ex.banned_restaurants:
        mask &= ~np.isin(index.restaurant_ids, list(ex.banned_restaurants))
    banned = ex.banned_dishes | ctx.shown
    if banned:
        mask &= ~np.isin(index.dish_ids, list(banned))
    hated = _columns(index, (tag("ingredient", name) for name in ex.hated_ingredients))
    if hated:
        mask &= ~index.tags[:, hated].any(axis=1)
    excluded = _columns(index, st.excluded)
    if excluded:
        mask &= ~index.tags[:, excluded].any(axis=1)
    required = _columns(index, st.required)
    if len(required) < len(st.required):
        return np.zeros(index.size, dtype=bool)
    if required:
        mask &= index.tags[:, required].all(axis=1)
    return mask


def _cosine(index: CatalogIndex, want: np.ndarray | None) -> np.ndarray:
    zeros = np.zeros(index.size, dtype=np.float64)
    if want is None or want.ndim != 1 or index.embeddings.shape[1] != want.shape[0]:
        return zeros
    norm = float(np.linalg.norm(want))
    if not np.isfinite(norm) or norm == 0.0:
        return zeros
    unit = (want / norm).astype(np.float32)
    return (index.embeddings @ unit).astype(np.float64)


def _long_term(index: CatalogIndex, ctx: Context) -> np.ndarray:
    lt = ctx.long_term
    x = np.zeros(index.size, dtype=np.float64)
    for t, w in lt.tag_weights.items():
        col = index.tag_column(t)
        if col is not None:
            x += w * index.tags[:, col]
    if lt.restaurant_weights:
        ids = np.fromiter(lt.restaurant_weights.keys(), dtype=np.int64)
        ws = np.fromiter(lt.restaurant_weights.values(), dtype=np.float64)
        order = np.argsort(ids)
        ids, ws = ids[order], ws[order]
        pos = np.clip(np.searchsorted(ids, index.restaurant_ids), 0, len(ids) - 1)
        x += np.where(ids[pos] == index.restaurant_ids, ws[pos], 0.0)
    x = np.maximum(x, 0.0)
    return x / (1.0 + x)


def score_all(index: CatalogIndex, ctx: Context) -> np.ndarray:
    scores = W_COSINE * _cosine(index, ctx.want_vec)
    preferred = ctx.session_tags.preferred
    if preferred:
        cols = _columns(index, preferred)
        if cols:
            scores += W_PREFERRED * index.tags[:, cols].sum(axis=1) / len(preferred)
    for name, weight in ctx.session_tag_weights.items():
        col = index.tag_column(name)
        if col is not None:
            scores += W_SESSION_TAGS * weight * index.tags[:, col]
    scores += W_LONG_TERM * _long_term(index, ctx)
    return scores


def search(index: CatalogIndex, ctx: Context, limit: int = SHORTLIST_SIZE) -> list[Candidate]:
    rows = np.flatnonzero(filter_mask(index, ctx))
    if rows.size == 0 or limit <= 0:
        return []
    scores = score_all(index, ctx)[rows]
    # Positions are in (-score, dish id) order. rows are ascending by dish id and lexsort is
    # stable, so ties keep id order.
    order = np.lexsort((index.dish_ids[rows], -scores))
    # Best eligible dish of each restaurant first (its first position in score order) ...
    _, first = np.unique(index.restaurant_ids[rows][order], return_index=True)
    chosen = np.sort(first)[:limit]
    # ... then fill up to the cap with the next-best remaining dishes, by score.
    if chosen.size < limit:
        rest = np.setdiff1d(np.arange(order.size), chosen, assume_unique=True)
        chosen = np.sort(np.concatenate([chosen, rest[: limit - chosen.size]]))
    best = order[chosen]
    return [
        Candidate(int(index.dish_ids[r]), int(index.restaurant_ids[r]), float(scores[i]))
        for i, r in zip(best, rows[best], strict=True)
    ]
